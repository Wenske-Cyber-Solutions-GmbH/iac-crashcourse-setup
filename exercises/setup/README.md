# Preparation: install the tools and run the setup check

Please complete these steps at least one week before the course. At the end, send us the output of the setup check. This lets us sort out problems (proxy, missing permissions, wrong version) before the course starts.

Plan for about 30 to 45 minutes. You need permission to install software on your laptop. If your IT does not allow that, talk to us early (see the section "If something goes wrong").

## What you need

| Tool | Version | What for |
|---|---|---|
| OpenTofu | exactly 1.13.10 | Describe and deploy infrastructure |
| Azure CLI (`az`) | 2.76 or newer | Sign in to the sandbox subscription |
| Git | current | Download the exercises and commit changes |
| Visual Studio Code | current | Editor, with the "OpenTofu" extension |

The OpenTofu version must match exactly, because all exercises and the pipeline are tested with this version. A newer version usually works too, but it causes differences in the course that we cannot sort out one by one.

## Installation

### Windows

Open Windows PowerShell or Windows Terminal. If `winget` is available:

```powershell
winget install --id Git.Git -e
winget install --id Microsoft.AzureCLI -e
winget install --id Microsoft.VisualStudioCode -e
winget install --id OpenTofu.Tofu -e --version 1.13.10
```

Without `winget`, download the installers from the vendors' sites:

- OpenTofu: release 1.13.10 on the OpenTofu download page (MSI installer or ZIP). With the ZIP, put `tofu.exe` in a folder that is listed in the `PATH` environment variable.
- Azure CLI: the MSI installer of the Azure CLI.
- Git for Windows and Visual Studio Code: the standard installer of each.

Then close all terminal windows and open a new one. Otherwise the shell does not know the new programs yet.

A note for PowerShell: in the exercises, the variable file always comes after `-var-file` with a space, for example `tofu plan -var-file lab1.local.tfvars`. PowerShell does not pass the form with an equals sign instead of a space on to OpenTofu unchanged. It splits the argument at the first dot. OpenTofu then stops with `Too many command line arguments`. So use the commands exactly as written in the exercises; in Bash and zsh they work the same way.

### macOS

With Homebrew:

```bash
brew install git azure-cli
brew install --cask visual-studio-code
brew install opentofu
```

Homebrew installs the latest OpenTofu version. Run `tofu version` to check that it says 1.13.10. If not, download release 1.13.10 (macOS, matching your processor: arm64 or amd64) from the OpenTofu releases page, unpack it, and put `tofu` in a folder in your `PATH`, for example `/usr/local/bin`. Compare the checksum of the download with the file `SHA256SUMS` of the same release.

### Linux

Install Git and Visual Studio Code with your package manager. For the Azure CLI and OpenTofu, follow the vendor's installation guide for your distribution, and choose version 1.13.10 for OpenTofu. Alternatively, download the OpenTofu release archive (linux, matching your processor), check the checksum against `SHA256SUMS` and put `tofu` in your `PATH`.

### VS Code: extension

Open Visual Studio Code, go to Extensions (Ctrl+Shift+X, on a Mac Cmd+Shift+X), search for "OpenTofu" and install the "OpenTofu" extension.

## First steps

### Your invitation

Before the course you receive an invitation from us. It contains:

- the host name of our GitLab (in this guide `<gitlab-host>`),
- your GitLab user name `course-<number>` and your two-digit number,
- the name of your resource group (`<resource-group>`),
- the subscription ID and the tenant ID of the sandbox (`<Subscription-ID>`, `<Sandbox-Tenant-ID>`),
- whether you sign in to Azure as a guest with your company account or with a course account.

One-time passwords are not in the invitation. You receive them from us separately. Never pass on passwords in chats, tickets or emails.

### Sign in to GitLab

1. Open `https://<gitlab-host>` in your browser. Our GitLab only accepts connections from networks whose outgoing address we have allowed; that is the network you work in on the course day. You cannot reach it from home or over a mobile network.
2. Sign in with `course-<number>` and the one-time password.
3. GitLab asks for a new password right away. Choose one you do not use anywhere else and store it in your password manager. You need it for Git and for the optional exercise 6.

### Get the exercises onto your laptop

The exercises are in the GitLab project `iac-course/labs`. You can read them there, but not change anything. Clone the project into a folder of your choice:

```bash
git clone https://<gitlab-host>/iac-course/labs.git
```

Git asks for a user name and password: `course-<number>` and your new GitLab password. If cloning does not work, for example because of the proxy, download the project as a ZIP file in the browser (on the project page `Code` > `Download source code` > `zip`) and unpack it. The setup files are then in the folder `labs/setup/`.

## Sign in to the sandbox

You sign in in one of two ways. Your invitation says which one applies to you.

- Guest with your company account: Microsoft sends you an email with an invitation to the sandbox tenant. Open the link in it and accept the invitation.
- Course account: you receive an account `course-<number>@...` with a one-time password. At the first sign-in you set your own password.

After that, the same for both ways:

1. When you first sign in to the sandbox, Microsoft asks for multi-factor authentication (MFA). When asked, set up the Microsoft Authenticator app on your smartphone, or use the method your company requires. Plan a few minutes for this. Without MFA, Azure rejects every create, change and delete from OpenTofu or the Azure CLI.
2. In the terminal, sign in directly to the sandbox tenant and make the sandbox subscription your default subscription:

   ```bash
   az login --tenant <Sandbox-Tenant-ID>
   az account set --subscription <Subscription-ID>
   ```

   A browser window opens. Sign in there with the account for the sandbox. If no browser opens on your machine, add `--use-device-code` to the first command. Without `--tenant`, the Azure CLI signs a guest account in to your own tenant and may not find the sandbox subscription.
3. Check that the sandbox subscription is active:

   ```bash
   az account show --query id --output tsv
   ```

   The output must be the subscription ID from the invitation.
4. Sign in to the Azure portal (`portal.azure.com`) in the browser. As a guest, switch to the sandbox directory afterwards: gear icon at the top right (Settings), then `Directories + subscriptions`, and `Switch` next to the sandbox directory. You only see your resource group after that. You need the portal in exercises 2, 3 and 5.

## Run the setup check

You find the check in this folder. It checks five things: the OpenTofu version, the Azure sign-in for the subscription from the invitation, read access to your resource group in this subscription, the download of the Azure provider (`tofu init` in a temporary folder that is deleted afterwards) and whether our GitLab is reachable. The check creates nothing in Azure and changes nothing, not even your default subscription. It prints no account data, tokens or answers from Azure, only "OK" or "ERROR" (German for "error") per step.

Run the check in the network you work in on the course day. From another network, the last step reports ERROR, because our GitLab only accepts allowed addresses. Enter the value for `<gitlab-host>` without `https://`; enter `<resource-group>` and `<subscription-id>` as in the invitation.

**macOS, Linux or Git Bash on Windows:**

```bash
./check.sh <gitlab-host> <resource-group> <subscription-id>
```

If the file is not executable, start it with `bash check.sh <gitlab-host> <resource-group> <subscription-id>`.

**Windows PowerShell (5.1 is enough):**

```powershell
powershell -ExecutionPolicy Bypass -File .\check.ps1 -GitLabHost <gitlab-host> -ResourceGroup <resource-group> -SubscriptionId <subscription-id>
```

The parameter `-ExecutionPolicy Bypass` applies to this one call only and does not change any setting on your machine. If your IT blocks running scripts, open `check.ps1` in an editor and run the five steps by hand (see below), or write to us.

### Expected output

On a fully set-up machine you see five lines:

```text
OK tofu version
OK az account show
OK az group show
OK tofu init
OK GitLab reachable
```

If there is a problem, the line says `ERROR <step>: <hint>` instead. The hint tells you what to check. All steps always run, even if one fails. No step takes longer than 120 seconds (`tofu init`); the GitLab check takes 15 seconds at most.

Send the lines as they are.

### Send the output to us

Copy the lines from the terminal and email them to your contact person for the course. This is safe: the lines contain no credentials. Still, have a quick look before you send them. Also tell us which network you ran the check in (company network, VPN or another one).

Even if everything shows "OK", send us the output. That way we know your machine is ready.

## Allowed destinations in the company proxy

If your company uses a proxy or a firewall with an allow list, ask your IT to allow the following destinations (HTTPS, port 443) for your laptop. The setup check shows what is missing.

For the setup check and the exercises on your laptop:

- Our GitLab: `<gitlab-host>` (host from the invitation). In addition, the outgoing address of your network must be allowed on our side; we clear that up with your IT in advance.
- OpenTofu registry and provider downloads: `registry.opentofu.org` and `github.com` (the registry resolves modules and providers to GitHub sources). The download of the release files is redirected to another GitHub host, which you see in the proxy log.
- Azure sign-in: `login.microsoftonline.com` (Microsoft Entra ID).
- Azure management: `management.azure.com` (Azure Resource Manager).
- GitLab Web IDE (if you work in the browser): `*.cdn.web-ide.gitlab-static.net`. The Web IDE loads its components from this address. If it is blocked, the IDE stays empty.

If a proxy with sign-in is involved, set the environment variables `HTTPS_PROXY` and `NO_PROXY` as your IT specifies, if needed. Do not enter credentials in files that you check in later.

## If something goes wrong

- **`tofu version` shows a different version:** Uninstall the other version, or make sure 1.13.10 comes first in the `PATH`. `where tofu` (Windows) or `which -a tofu` (macOS, Linux) shows all locations.
- **`az account show` fails:** Sign in with `az login --tenant <Sandbox-Tenant-ID>` and check the subscription ID you gave to the check. As a guest, you must have accepted the invitation from Microsoft. For further errors, send us the line from the check, not the output of `az`.
- **`az group show` fails:** Check the name of the resource group for typos and whether you are signed in with the account for the sandbox. After that, contact us, because a role is probably missing.
- **`tofu init` hangs or fails:** Almost always the proxy. Check the allowed destinations above, above all `registry.opentofu.org` and `github.com`.
- **Error messages with "certificate", "x509" or "SSL" (also with `az login` or `git clone`):** Your company probably inspects encrypted traffic (TLS inspection) and uses its own root certificate for that. The tools do not know this certificate on their own. Ask your IT for the file with the company's root certificate (PEM format, extension `.pem` or `.crt`) and set it up as follows. The paths are placeholders; replace them with the location of your file:
  - OpenTofu (Go): on Windows and macOS it uses the system certificate store. On Linux, set `SSL_CERT_FILE=<path-to-ca-file>` (or `SSL_CERT_DIR=<folder>`).
  - Azure CLI (Python): it uses its own certificate bundle and needs `REQUESTS_CA_BUNDLE=<path-to-ca-file>`.
  - Git: `git config --global http.sslCAInfo <path-to-ca-file>`.

  Never turn off certificate checking. Send us the ERROR line from the check (not the output of `az`). The check tells a "certificate problem" from "blocked", which helps us when we sort it out with your IT.
- **GitLab not reachable:** Check the host name, whether you are in the allowed network (see "Sign in to GitLab"), the VPN connection and the proxy allow list.
- **`git clone` reports "HTTP Basic: Access denied":** Usually the one-time password has not been replaced yet. Git does not accept it, even if you type it correctly. First sign in in the browser and set your new password (see "Sign in to GitLab"), then clone with the new password. If your password manager or keychain has stored an old password for the GitLab host, delete that entry.

### Fallback: Azure Cloud Shell

If you cannot fix something on your laptop, you can do exercises 1 to 5 in the Azure Cloud Shell in the browser as a last resort (`portal.azure.com`, Cloud Shell icon, in the sandbox directory). First select the sandbox subscription there with `az account set --subscription <Subscription-ID>`. Download OpenTofu yourself, version 1.13.10, into your home directory, because the preinstalled version may differ.

Our GitLab is not reachable from the Cloud Shell: it connects from address ranges that many Azure customers share, and we do not allow those. So download the exercises on your laptop in the browser as a ZIP file (project `iac-course/labs`, `Code` > `Download source code` > `zip`) and upload the file in the Cloud Shell with `Manage files` > `Upload`. Unpack it there with `unzip`.

Expect data loss: the Cloud Shell ends a session after 20 minutes without input. In a session without your own storage account (ephemeral session), all files are gone after that, including OpenTofu, your changes and the local state. Download changed files before every break (`Manage files` > `Download`).

Exercise 6 runs in the browser anyway. The extra `extra/03-state-in-gitlab` needs our GitLab and therefore does not work in the Cloud Shell. Please tell us in advance if you depend on this fallback. Then we work out together how you can take part in the other exercises.
