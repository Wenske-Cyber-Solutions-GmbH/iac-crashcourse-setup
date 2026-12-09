# Usage: ruby fake_gitlab.rb <scenario.json> <rendered.rb> <result.json> (in-memory GitLab fake)
require 'json'
require 'digest'
require 'date' # loaded in a Rails process; Member#expires_at is a date column

SCENARIO = JSON.parse(File.read(ARGV.fetch(0)))
SCRIPT = ARGV.fetch(1)
RESULT = ARGV.fetch(2)
FAULTS = SCENARIO.fetch('faults', {})
$events = []

class Time
  def self.current
    now
  end
end

module Gitlab
  module Access
    NO_ACCESS = 0
    MINIMAL_ACCESS = 5
    GUEST = 10
    PLANNER = 15
    REPORTER = 20
    DEVELOPER = 30
    MAINTAINER = 40
    OWNER = 50
    AccessDeniedError = Class.new(StandardError)
  end

  module VisibilityLevel
    PRIVATE = 0
    INTERNAL = 10
    PUBLIC = 20
    NAMES = { 0 => 'private', 10 => 'internal', 20 => 'public' }.freeze
  end
end

module Store
  USERS = []
  MEMBERS = []
  GROUPS = []
  PROJECTS = []
  GHOST = []
  RUNNERS = []
  @next_id = 1000

  def self.next_id
    @next_id += 1
  end
end

class FakeErrors
  def initialize
    @messages = []
  end

  def add(_attribute, message)
    @messages << message
  end

  def any?
    !@messages.empty?
  end

  def empty?
    @messages.empty?
  end

  def full_messages
    @messages.dup
  end
end

# Shared by the model fakes: persisted flag and errors.
module FakeRecord
  def persisted?
    @persisted != false
  end

  def errors
    @errors ||= FakeErrors.new
  end

  def mark_unsaved(message)
    @persisted = false
    errors.add(:base, message)
    self
  end
end

class Rel
  include Enumerable

  def initialize(rows)
    @rows = rows
  end

  def each(&block)
    @rows.each(&block)
  end

  def exists?
    !@rows.empty?
  end

  def empty?
    @rows.empty?
  end

  def present?
    !@rows.empty?
  end

  def order(*)
    self
  end

  def includes(*)
    self
  end

  def load
    self
  end

  def take
    @rows.first
  end

  def first
    @rows.first
  end

  def select(field = nil, &block)
    return Rel.new(@rows.select(&block)) if block

    @rows.map { |row| row.public_send(field) }
  end

  def where(**conditions)
    Rel.new(@rows.select { |row| conditions.all? { |key, value| row.public_send(key) == value } })
  end

  def find_by(**conditions)
    where(**conditions).first
  end
end

def fault?(name, key = nil)
  value = FAULTS[name]
  return false if value.nil?
  return value == true || value == key || (value.is_a?(Array) && value.include?(key)) if key

  value == true
end

class User
  include FakeRecord
  ATTRS = %i[id username email name projects_limit can_create_group external admin bot state organization_id].freeze
  attr_accessor(*ATTRS)
  attr_accessor :password_digest, :password_expires_at
  BLOCKABLE = %w[active deactivated ldap_blocked blocked_pending_approval].freeze

  def initialize(attrs)
    defaults = { admin: false, bot: false, state: 'active', projects_limit: 0, can_create_group: false,
                 external: true, organization_id: nil }
    defaults.merge(attrs).each { |key, value| public_send("#{key}=", value) }
  end

  def email
    raise 'e-mail unreadable' if fault?('email_raises')

    @email
  end

  def admin?
    admin == true
  end

  def bot?
    bot == true
  end

  def external?
    external == true
  end

  def reload
    self
  end

  def block
    if fault?('block_fails', username)
      errors.add(:state, 'cannot be blocked')
      false
    elsif BLOCKABLE.include?(state)
      self.state = 'blocked'
      $events << ['block', username]
      true
    else
      errors.add(:state, 'cannot transition via "block"')
      false
    end
  end

  def sticky
    FAULTS.fetch('sticky_user', {})
  end

  def apply_sticky
    sticky.each { |key, value| public_send("#{key}=", value) }
  end

  def update!(attrs)
    raise 'update failed' if fault?('user_update_raises', username)

    attrs.each do |key, value|
      next if fault?('user_update_ignores', key.to_s)

      case key.to_s
      when 'password_confirmation'
        next
      when 'password'
        raise 'password confirmation does not match' unless value == attrs[:password_confirmation]

        self.password_digest = Digest::SHA256.hexdigest(value)
      when 'password_expires_at'
        self.password_expires_at = value
      else
        public_send("#{key}=", value) unless sticky.key?(key.to_s)
      end
    end
    $events << ['user_update', username, attrs.keys.map(&:to_s).sort]
    true
  end

  def self.admins
    Rel.new(Store::USERS.select(&:admin?))
  end

  def self.find_by(username:)
    Store::USERS.find { |user| user.username == username }
  end

  def self.find_by_username(username)
    Store::USERS.find { |user| user.username.casecmp?(username.to_s) }
  end
end

class Member
  include FakeRecord
  attr_accessor :user_id, :source_type, :source_id, :access_level, :requested, :expires_at

  def initialize(attrs)
    { requested: false, expires_at: nil }.merge(attrs).each { |key, value| public_send("#{key}=", value) }
  end

  def user
    Store::USERS.find { |candidate| candidate.id == user_id }
  end

  def source_path
    list = source_type == 'Project' ? Store::PROJECTS : Store::GROUPS
    list.find { |source| source.id == source_id }&.full_path
  end

  def update!(access_level:, **rest)
    raise ArgumentError, "unknown attributes #{rest.keys.inspect}" unless (rest.keys - [:expires_at]).empty?

    self.access_level = access_level unless fault?('member_update_ignores', user&.username)
    if rest.key?(:expires_at) && !fault?('member_update_ignores_expiry')
      self.expires_at = rest[:expires_at]
    end
    $events << ['member_update', user&.username, source_path, access_level, rest[:expires_at]&.to_s]
    true
  end

  def self.where(**conditions)
    raise 'database unavailable' if fault?('member_where_raises')

    Rel.new(Store::MEMBERS).where(**conditions)
  end
end

class ProjectMember
  def self.where(**conditions)
    raise 'database unavailable' if fault?('project_member_where_raises')

    Member.where(**conditions.merge(source_type: 'Project'))
  end
end

class Namespace
  include FakeRecord
  attr_accessor :id, :path, :name, :visibility_level, :parent_id, :request_access_enabled, :organization_id,
                :shared_runners_enabled, :allow_descendants_override_disabled_shared_runners

  # As app/models/namespace.rb at v19.6.0-ee: three settings, derived from two columns.
  SR_DISABLED_AND_UNOVERRIDABLE = 'disabled_and_unoverridable'
  SR_DISABLED_AND_OVERRIDABLE = 'disabled_and_overridable'
  SR_ENABLED = 'enabled'
  SHARED_RUNNERS_SETTINGS = [SR_DISABLED_AND_UNOVERRIDABLE, SR_DISABLED_AND_OVERRIDABLE, SR_ENABLED].freeze

  def initialize(attrs)
    { visibility_level: Gitlab::VisibilityLevel::PRIVATE, parent_id: nil, request_access_enabled: true,
      organization_id: 1, shared_runners_enabled: true,
      allow_descendants_override_disabled_shared_runners: false }.merge(attrs).each { |key, value| public_send("#{key}=", value) }
  end

  def shared_runners_setting
    if shared_runners_enabled
      SR_ENABLED
    elsif allow_descendants_override_disabled_shared_runners
      SR_DISABLED_AND_OVERRIDABLE
    else
      SR_DISABLED_AND_UNOVERRIDABLE
    end
  end

  def full_path
    path
  end

  def visibility
    Gitlab::VisibilityLevel::NAMES.fetch(visibility_level)
  end

  def reload
    self
  end
end

class Group < Namespace
  def members
    Rel.new(Store::MEMBERS.select { |m| m.source_type == 'Namespace' && m.source_id == id && !m.requested })
  end

  def update!(attrs)
    attrs.each { |key, value| public_send("#{key}=", value) unless fault?('group_update_ignores', key.to_s) }
    $events << ['group_update', path, attrs.keys.map(&:to_s).sort]
    true
  end

  def self.find_by_full_path(path)
    Store::GROUPS.find { |group| group.full_path.casecmp?(path) }
  end
end

AccessLevel = Struct.new(:access_level)

class ProtectedBranch
  include FakeRecord
  attr_accessor :name, :push_access_levels, :merge_access_levels

  def initialize(name, push, merge)
    @name = name
    @push_access_levels = push.map { |level| AccessLevel.new(level) }
    @merge_access_levels = merge.map { |level| AccessLevel.new(level) }
  end
end

class BranchRel < Rel
  def initialize(project, rows)
    @project = project
    super(rows)
  end

  def where(name:)
    BranchRel.new(@project, @rows.select { |branch| branch.name == name })
  end

  def destroy_all
    @project.branches -= @rows
    $events << ['branch_destroy', @project.full_path, @rows.map(&:name)]
    @rows
  end
end

class CiCdSettings
  attr_accessor :group_runners_enabled, :keep_latest_artifact, :pipeline_variables_minimum_override_role

  def initialize
    @group_runners_enabled = true
    @keep_latest_artifact = true
    @pipeline_variables_minimum_override_role = 'developer'
  end

  def update!(attrs)
    attrs.each { |key, value| public_send("#{key}=", value) }
    true
  end
end

class Project
  include FakeRecord
  # Stored in project_settings; Project#update! saves it through the delegation.
  SETTINGS = %i[visibility_level request_access_enabled shared_runners_enabled
                only_allow_merge_if_pipeline_succeeds only_allow_merge_if_all_discussions_are_resolved
                auto_cancel_pending_pipelines protect_merge_request_pipelines].freeze
  attr_accessor :id, :path, :namespace, :branches, :ci_cd_settings, *SETTINGS
  AUTO_CANCEL = %w[disabled enabled].freeze

  # Rails enum: reads as the name, rejects unknown values.
  def auto_cancel_pending_pipelines=(value)
    value = AUTO_CANCEL[value] if value.is_a?(Integer)
    raise ArgumentError, "'#{value}' is not a valid auto_cancel_pending_pipelines" unless AUTO_CANCEL.include?(value.to_s)

    @auto_cancel_pending_pipelines = value.to_s
  end

  def initialize(attrs)
    attrs = attrs.dup
    group_runners = attrs.key?(:group_runners_enabled) ? attrs.delete(:group_runners_enabled) : true
    { visibility_level: Gitlab::VisibilityLevel::PRIVATE, request_access_enabled: true, shared_runners_enabled: true,
      only_allow_merge_if_pipeline_succeeds: false, only_allow_merge_if_all_discussions_are_resolved: false,
      auto_cancel_pending_pipelines: 'enabled', protect_merge_request_pipelines: true,
      branches: [] }.merge(attrs).each { |key, value| public_send("#{key}=", value) }
    @ci_cd_settings = CiCdSettings.new
    @ci_cd_settings.group_runners_enabled = group_runners
  end

  def full_path
    "#{namespace.full_path}/#{path}"
  end

  def namespace_id
    namespace.id
  end

  def visibility
    Gitlab::VisibilityLevel::NAMES.fetch(visibility_level)
  end

  def project_members
    Rel.new(Store::MEMBERS.select { |m| m.source_type == 'Project' && m.source_id == id && !m.requested })
  end

  def protected_branches
    BranchRel.new(self, branches)
  end

  # Project runners assigned to this project (has_many :runners, through: :runner_projects).
  def runners
    Rel.new(Store::RUNNERS.select { |runner| runner.project_paths.include?(full_path) })
  end

  # ProjectTeam#add_member(user, access_level, current_user: nil, expires_at: nil, ...) at v19.6.0-ee.
  def add_member(user, level, expires_at: nil)
    expires_at = nil if fault?('add_member_ignores_expiry')
    member = Member.new(user_id: user.id, source_type: 'Project', source_id: id, access_level: level,
                        expires_at: expires_at)
    return member.mark_unsaved('Access level is invalid') if fault?('add_member_unsaved', full_path)
    return member if fault?('add_member_not_stored', full_path)

    Store::MEMBERS << member
    $events << ['add_member', user.username, full_path, level]
    member
  end

  def update!(attrs)
    attrs.each { |key, value| public_send("#{key}=", value) unless fault?('project_update_ignores', key.to_s) }
    $events << ['project_update', full_path, attrs.keys.map(&:to_s).sort]
    true
  end

  def self.find_by_full_path(path)
    Store::PROJECTS.find { |project| project.full_path.casecmp?(path) }
  end

  def self.where(id:)
    Rel.new(Store::PROJECTS.select { |project| Array(id).include?(project.id) })
  end
end

ServiceResponse = Struct.new(:payload)

module Ci
  # Enums read as names; active is false for a paused runner.
  class Runner
    attr_accessor :id, :description, :runner_type, :locked, :run_untagged, :access_level, :active, :tags,
                  :project_paths, :managers

    def initialize(attrs)
      { runner_type: 'project_type', locked: true, run_untagged: false, access_level: 'not_protected', active: true,
        tags: [], project_paths: [], managers: 1 }.merge(attrs).each { |key, value| public_send("#{key}=", value) }
    end

    def tag_list
      tags
    end

    def projects
      Store::PROJECTS.select { |project| project_paths.include?(project.full_path) }
    end

    def runner_managers
      Rel.new(Array.new(managers) { |index| index })
    end

    # Ci::Runner#assign_to(project, current_user) adds the project; false on error.
    def assign_to(project, _user = nil)
      $events << ['assign_runner', description, project.full_path]
      return false if fault?('assign_runner_fails', description)

      project_paths << project.full_path
      true
    end

    def errors
      Struct.new(:full_messages).new(['assignment refused'])
    end

    def self.find_by(id:)
      Store::RUNNERS.find { |runner| runner.id == id }
    end

    def self.instance_type
      Rel.new(Store::RUNNERS.select { |runner| runner.runner_type == 'instance_type' })
    end
  end
end

module Organizations
  class Organization
    Record = Struct.new(:id)

    def self.first
      FAULTS['no_organization'] ? nil : Record.new(1)
    end
  end
end

module Users
  class CreateService
    def initialize(_current_user, params)
      @params = params
    end

    def execute
      params = @params
      $events << ['user_create', params.reject { |key, _| key.to_s.start_with?('password') }.map { |k, v| [k.to_s, v] }.to_h]
      user = User.new(id: Store.next_id, username: params[:username], email: params[:email], name: params[:name],
                      projects_limit: params[:projects_limit], can_create_group: params[:can_create_group],
                      external: params[:external] == true, organization_id: params[:organization_id])
      user.password_digest = Digest::SHA256.hexdigest(params[:password].to_s)
      if params[:password].to_s.empty? || params[:password] != params[:password_confirmation]
        user.mark_unsaved('Password confirmation does not match')
      elsif params[:organization_id].nil?
        # Without organization_id the personal namespace gets no organization.
        user.mark_unsaved("Namespace organization can't be blank")
      elsif fault?('user_create_unsaved') || Store::USERS.any? { |other| other.username.casecmp?(params[:username]) }
        user.mark_unsaved('Username has already been taken')
      elsif fault?('user_create_not_stored')
        $events << ['user_not_stored', params[:username]]
      else
        user.apply_sticky
        Store::USERS << user
      end
      ServiceResponse.new(user: user)
    end
  end

  class GhostUserMigration
    def self.exists?(user_id:)
      raise 'database unavailable' if fault?('ghost_exists_raises')

      Store::GHOST.include?(user_id)
    end

    def self.create!(user:)
      Store::GHOST << user.id unless Store::GHOST.include?(user.id)
    end
  end

  class DestroyService
    def initialize(current_user)
      @current_user = current_user
    end

    def execute(user, _options = {})
      raise Gitlab::Access::AccessDeniedError, 'not allowed' if fault?('destroy_denied', user.username)

      if fault?('destroy_solo_owned_groups', user.username)
        user.errors.add(:base, 'You must transfer ownership or delete groups before you can remove user')
      end
      return user if user.errors.any?

      user.block unless fault?('destroy_skips_block', user.username)
      Store::MEMBERS.reject! { |m| m.user_id == user.id } unless fault?('destroy_keeps_members', user.username)
      GhostUserMigration.create!(user: user) unless fault?('destroy_no_migration', user.username)
      $events << ['destroy', user.username]
      nil
    end
  end
end

module Groups
  # disabled_and_unoverridable sets both group columns and switches its projects off.
  class UpdateSharedRunnersService
    def initialize(group, _current_user, params)
      @group = group
      @params = params
    end

    def execute
      setting = @params[:shared_runners_setting]
      $events << ['shared_runners_service', @group.path, setting]
      return { status: :error, message: 'Operation not allowed', http_status: 403 } if fault?('shared_runners_service_error', @group.path)
      return { status: :success } if fault?('shared_runners_service_ignores', @group.path)
      unless Namespace::SHARED_RUNNERS_SETTINGS.include?(setting)
        return { status: :error, message: "state must be one of: #{Namespace::SHARED_RUNNERS_SETTINGS.join(', ')}" }
      end

      case setting
      when Namespace::SR_DISABLED_AND_UNOVERRIDABLE
        @group.shared_runners_enabled = false
        @group.allow_descendants_override_disabled_shared_runners = false
        Store::PROJECTS.select { |project| project.namespace.equal?(@group) }.each { |project| project.shared_runners_enabled = false }
      when Namespace::SR_DISABLED_AND_OVERRIDABLE
        @group.shared_runners_enabled = false
        @group.allow_descendants_override_disabled_shared_runners = true
      else
        @group.shared_runners_enabled = true
        @group.allow_descendants_override_disabled_shared_runners = false
      end
      { status: :success }
    end
  end

  class CreateService
    def initialize(_current_user, params)
      @params = params
    end

    def execute
      $events << ['group_create', @params[:path], @params[:visibility_level], @params[:organization_id]]
      group = Group.new(id: Store.next_id, path: @params[:path], name: @params[:name],
                        visibility_level: @params[:visibility_level], organization_id: @params[:organization_id])
      if fault?('group_create_unsaved', @params[:path]) || @params[:organization_id].nil?
        group.mark_unsaved('Organization is invalid')
      else
        Store::GROUPS << group
      end
      ServiceResponse.new(group: group)
    end
  end
end

module Projects
  class CreateService
    def initialize(current_user, params)
      @current_user = current_user
      @params = params
    end

    def execute
      namespace = Store::GROUPS.find { |group| group.id == @params[:namespace_id] }
      namespace = PERSONAL_NAMESPACE if namespace.nil? || fault?('project_create_personal', @params[:path])
      project = Project.new(id: Store.next_id, path: @params[:path], namespace: namespace,
                            visibility_level: @params[:visibility_level])
      if fault?('project_create_unsaved', @params[:path])
        project.mark_unsaved('Path has already been taken')
      elsif fault?('project_create_not_stored', @params[:path])
        $events << ['project_not_stored', project.full_path]
      else
        Store::PROJECTS << project
        $events << ['project_create', project.full_path]
      end
      project
    end
  end
end

module ProtectedBranches
  class CreateService
    def initialize(project, _current_user, params)
      @project = project
      @params = params
    end

    def execute
      branch = ProtectedBranch.new(@params[:name],
                                   @params[:push_access_levels_attributes].map { |a| a[:access_level] },
                                   @params[:merge_access_levels_attributes].map { |a| a[:access_level] })
      return branch.mark_unsaved('Name has already been taken') if fault?('protect_unsaved', @project.full_path)
      return branch if fault?('protect_not_stored', @project.full_path)

      @project.branches += [branch]
      $events << ['branch_create', @project.full_path, branch.name]
      branch
    end
  end
end

module ActiveRecord
  class Base
    def self.transaction
      snapshot = Store::PROJECTS.map { |project| [project, project.branches.dup] }
      yield
    rescue StandardError
      snapshot.each { |project, branches| project.branches = branches }
      $events << ['rollback']
      raise
    end
  end
end

# --- build the world
def find_source(type, path)
  list = type == 'Project' ? Store::PROJECTS : Store::GROUPS
  list.find { |source| source.full_path == path } || raise("scenario: unknown #{type} #{path}")
end

admin_spec = SCENARIO.fetch('admin', {})
if admin_spec
  Store::USERS << User.new({ id: 1, username: 'root', email: 'root@example.invalid', admin: true, external: false,
                             projects_limit: 100, can_create_group: true, organization_id: 1 }
                           .merge(admin_spec.map { |k, v| [k.to_sym, v] }.to_h))
end
PERSONAL_NAMESPACE = Namespace.new(id: 1, path: 'root')
SCENARIO.fetch('groups', []).each do |spec|
  Store::GROUPS << Group.new({ id: Store.next_id, name: spec['path'] }.merge(spec.map { |k, v| [k.to_sym, v] }.to_h))
end
SCENARIO.fetch('projects', []).each do |spec|
  group_path, _, name = spec.fetch('path').rpartition('/')
  attrs = spec.reject { |key, _| key == 'path' }.map { |k, v| [k.to_sym, v] }.to_h
  Store::PROJECTS << Project.new({ id: Store.next_id, path: name, namespace: find_source('Namespace', group_path) }.merge(attrs))
end
SCENARIO.fetch('users', []).each do |spec|
  Store::USERS << User.new({ id: Store.next_id }.merge(spec.map { |k, v| [k.to_sym, v] }.to_h))
end
SCENARIO.fetch('members', []).each do |spec|
  user = Store::USERS.find { |candidate| candidate.username == spec.fetch('user') }
  type = spec.fetch('source_type', 'Project')
  expires = spec['expires_at'] && Date.parse(spec['expires_at'])
  Store::MEMBERS << Member.new(user_id: user.id, source_type: type, source_id: find_source(type, spec.fetch('source')).id,
                               access_level: spec.fetch('level'), requested: spec.fetch('requested', false),
                               expires_at: expires)
end
SCENARIO.fetch('protected', []).each do |spec|
  project = find_source('Project', spec.fetch('project'))
  project.branches += [ProtectedBranch.new(spec.fetch('name'), spec.fetch('push'), spec.fetch('merge'))]
end
SCENARIO.fetch('runners', []).each do |spec|
  Store::RUNNERS << Ci::Runner.new(spec.map { |k, v| [k.to_sym, v] }.to_h)
end
SCENARIO.fetch('ghost', []).each do |username|
  Store::GHOST << Store::USERS.find { |user| user.username == username }.id
end

# --- run the script like gitlab-rails runner: an uncaught exception exits 1
status = 0
crash = nil
begin
  load SCRIPT
rescue SystemExit => e
  status = e.status
rescue Exception => e # rubocop:disable Lint/RescueException
  status = 1
  crash = "#{e.class}: #{e.message}"
  warn "crash: #{crash}"
end

username_of = ->(id) { Store::USERS.find { |user| user.id == id }&.username }
result = {
  'exit' => status,
  'crash' => crash,
  'users' => Store::USERS.map do |user|
    { 'username' => user.username, 'email' => user.instance_variable_get(:@email), 'external' => user.external,
      'projects_limit' => user.projects_limit, 'can_create_group' => user.can_create_group,
      'admin' => user.admin, 'state' => user.state, 'password_sha256' => user.password_digest,
      'password_expires_at' => !user.password_expires_at.nil?, 'organization_id' => user.organization_id }
  end,
  'members' => Store::MEMBERS.map do |member|
    { 'user' => member.user&.username, 'source_type' => member.source_type, 'source' => member.source_path,
      'level' => member.access_level, 'requested' => member.requested, 'expires_at' => member.expires_at&.to_s }
  end,
  'groups' => Store::GROUPS.map do |group|
    { 'path' => group.full_path, 'visibility_level' => group.visibility_level,
      'request_access_enabled' => group.request_access_enabled, 'parent_id' => group.parent_id,
      'organization_id' => group.organization_id, 'shared_runners_setting' => group.shared_runners_setting }
  end,
  'projects' => Store::PROJECTS.map do |project|
    settings = project.ci_cd_settings
    Project::SETTINGS.map { |key| [key.to_s, project.public_send(key)] }.to_h.merge(
      'path' => project.full_path,
      'group_runners_enabled' => settings.group_runners_enabled,
      'keep_latest_artifact' => settings.keep_latest_artifact,
      'pipeline_variables_minimum_override_role' => settings.pipeline_variables_minimum_override_role,
      'protected' => project.branches.map do |branch|
        { 'name' => branch.name, 'push' => branch.push_access_levels.map(&:access_level),
          'merge' => branch.merge_access_levels.map(&:access_level) }
      end
    )
  end,
  'ghost' => Store::GHOST.map { |id| username_of.call(id) },
  'events' => $events
}
File.write(RESULT, JSON.generate(result))
exit status
