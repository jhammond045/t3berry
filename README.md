# T3Berry · 0.2.0 public beta

[Website and downloads](https://jhammond045.github.io/t3berry/) · [GitHub releases](https://github.com/jhammond045/t3berry/releases) · [Report a problem](https://github.com/jhammond045/t3berry/issues)

Use a BlackBerry OS 7 keyboard to start a T3 Code task, answer a question,
or check a thread while the work runs on your computer. The phone talks
to your own gateway over SSH. You can use it on a trusted home Wi-Fi
network without an account with us, a relay or Tailscale.

**Beta hardware target** — BlackBerry Bold 9900 with OS 7.1. The public
client has passed Java ME emulator tests. Installation, microphone and
trackpad behavior on a physical phone still need confirmation. BlackBerry
10 and Android devices use different runtimes.

## Install on the computer

Use Linux or macOS with a running [T3 Code](https://t3.codes/) server, a
working `t3` command, an authenticated agent and at least one project.
The first run downloads dependencies. Install [uv](https://docs.astral.sh/uv/)
or use Python 3 with venv and pip. The launcher can install a private copy
of uv and fetch Python 3.12. No global Python packages or sudo needed.

1. Download the [complete beta kit](https://jhammond045.github.io/t3berry/T3Berry-0.2.0.zip) on your computer and check its [checksum](https://jhammond045.github.io/t3berry/SHA256SUMS).
2. Extract it, open a terminal in the extracted directory and run
   `bash ./t3berry setup`. Confirm the computer's Wi-Fi IPv4 address.
   Use `bash ./t3berry setup --bind 192.168.1.42` to specify your own address
   if the suggested one belongs to a VPN or another interface.
3. Leave that terminal open. Allow inbound TCP on the selected port
   (default 8799) only from your phone or trusted local network. Keep the
   gateway off the public internet. Anyone with a paired phone and its
   PIN can direct agents with your account's permissions.

### Using npm instead

With Node 18 or newer, install the [gateway tarball](https://jhammond045.github.io/t3berry/t3berry-0.2.0.tgz) using
`npm install -g ./t3berry-0.2.0.tgz`, then run `t3berry setup`. Use
`t3berry` in place of `bash ./t3berry` for the commands below. The phone
needs the [JAD](https://jhammond045.github.io/t3berry/t3berry.jad) and
[JAR](https://jhammond045.github.io/t3berry/t3berry.jar) from the same release.

## Install on the phone

1. Connect the phone to the same trusted Wi-Fi network. Copy **both**
   `t3berry.jad` and `t3berry.jar` into the same folder via USB mass storage
   or Bluetooth. Eject the drive. On the phone, open Files, select
   `t3berry.jad` and choose Download. Allow Wi-Fi and Internet access.
2. Launch T3Berry, enter the address and port from the computer, leave
   the bridge fields empty and choose **Connect** in the menu.
3. Compare the entire SHA256 fingerprint on both screens. If anything
   differs, cancel. Otherwise enter the nine-digit code from the computer,
   choose a unique 6–12 digit PIN twice and select **Pair**. Use number
   lock on the physical keyboard. The code expires in five minutes or
   after five failed attempts. Run `bash ./t3berry pair` in another terminal
   for a fresh code.
4. Select **local → Projects**, pick a project and choose **New thread**.
   Read the draft before choosing **Send**. The project's defaults apply.

## Use it

| Key | Action |
| --- | --- |
| Trackpad or Enter | Open selection |
| Back | Return to the previous view or discard a draft |
| R / N | Reply in a conversation or start a thread in a project |
| V | Start or stop optional voice input |
| U | Refresh |
| T / B | Top or bottom |
| P / O | Newer or older page |

Active includes unsettled work. Busy shows running or starting work.
Waiting shows pending requests. Finished shows completed, unsettled
threads. Settled shows past work. Approvals and changing settlement still
use T3 Code. Conversations show text, eight chunks per page, and refresh
every eight seconds at the bottom of a busy thread. If delivery is uncertain,
check the thread before retrying. The gateway never retries a write automatically.

### Voice

Stop the foreground gateway with Ctrl-C and rerun `bash ./t3berry setup --voice`.
This downloads the English Whisper base model and optional dependencies.
Pairing survives restarts. Unlock again, allow recording and press **V**
or **Mic**. Stop within 55 seconds. The gateway transcribes in memory on
your computer. Edit the text before sending. The gateway does not save
recordings. Use `--no-voice` to turn this feature off.

### Administration

Run the commands from the extracted kit. The launcher copies the runtime
into `~/.local/share/t3berry/0.2.0`. Its settings, SSH host key and device
records are separate, under `~/.config/t3berry-gateway`. Keep that directory private.

| Command after `bash ./t3berry` | Effect |
| --- | --- |
| `doctor` | Check the CLI and T3 database compatibility |
| `setup --background` | Install a user service for systemd or a macOS LaunchAgent |
| `stop-service` | Remove that service, keeping the configuration |
| `serve` | Run the saved configuration in the foreground |
| `devices` | List paired device IDs and enrollment times |
| `pair` | Replace any outstanding code with one for a new phone |
| `revoke DEVICE_ID` | Revoke that phone and cancel outstanding codes |
| `setup --machines desk laptop` | Add your existing SSH aliases alongside local |
| `setup --machines` | Remove the extra machines |

Stop an existing foreground process before running setup again. Include
`--background` again to update a running service. A remote alias needs
noninteractive SSH with a verified host key, Python 3 and T3 installed for
that user. Every paired device can see all enabled machines. Use a separate
gateway for a different access boundary. The gateway reads T3's SQLite
projections in read-only mode at `~/.t3/userdata/statev2.sqlite` and uses
the CLI for writes. Future T3 schema changes can break browsing.

For a lost phone, revoke its ID immediately. Revocation blocks its next
request, including on open sessions. A task already sent continues running.
**Forget device** on the phone clears local settings only. If the address
changes, revoke the old pairing, forget the device, and pair again. Reserve
the computer's LAN address to avoid that step. The app locks on pause or
after ten minutes without navigation. Unsaved drafts are lost on lock.
Use a device password. The phone's private app storage holds a device
token, host fingerprint and any bridge secret. It does not save the PIN.

To uninstall, stop the gateway, remove the service if installed and delete
the application from the phone. Remove the local runtime directory above.
Deleting the configuration directory destroys the host identity and all
pairings. It does not remove T3 Code or its projects.

### Optional remote connection

T3Berry works with a self-hosted BerrySSH WebSocket bridge. There is no
operated relay. On a private Tailscale connection use `setup --bind` with
the gateway's tailnet IPv4 address and `--peer` with the bridge's address.
Restrict the bridge identity to the gateway port in the tailnet policy.
The phone itself does not join the tailnet.

The source includes `tools/wsbridge.py`. Use a private config with a
random shared secret, a loopback listener behind your proxy and one named
target pointing at the gateway port. On the phone enter the bridge host
and port (1024–65535), path, target and key. Verify the **gateway**
fingerprint. The outer WebSocket uses plain HTTP, exposing routing metadata.
The inner SSH session carries credentials, messages and audio. Keep the
bridge secret private and rotate it after a device loss. Do not forward
the gateway port directly from the internet.

## Development

The source archive contains the gateway, phone client and release scripts.
Use JDK 8, Python with uv, Node with npm, curl, shasum, zip and unzip.
Set JAVA8_HOME to the JDK directory and put its bin directory on PATH.

```sh
uv sync --frozen --python 3.12
lib/fetch.sh
./build.sh
tests/check.sh
.venv/bin/python tools/release.py
```

The checks run isolated gateway tests and MicroEmulator through both
direct and bridged pairing. Writes go to a test CLI. For a local read-only
integration check against your own T3 server run
`.venv/bin/python tests/smoke_install.py`. It uses loopback and a disposable
gateway identity. The target is a local beta, with no independent security
audit. Use trusted networks and review access before enabling agents.

T3Berry is an independent project based on ClaudeBerry and BerrySSH.
See NOTICE.md and LICENSE for credits and GPL-2.0-or-later terms.
