# 0.2.0 beta release checklist

- Build from a clean checkout using the README steps. Keep the client universal.
  Never add gateway configuration, a private installer, shell history, or a live
  pairing code to a release.
- Run the emulator checks. Test a clean installation on a physical Bold 9900,
  including the Wi-Fi permission prompt, first pairing, a wrong code, PIN
  unlock after restart, typing, voice review, reconnect and revocation. Use
  a disposable T3 project for real starts and replies.
- Extract the release kit on macOS and Linux. Run setup against a local test
  instance. Verify the optional service starts and stops. Keep any unverified
  platform or device behavior explicit in the notes.
- Verify SHA256SUMS. Upload the entire contents of dist together on a trusted
  HTTPS host. Keep the source archive next to the binaries. The static page
  uses relative links. Use text/vnd.sun.j2me.app-descriptor for .jad and
  application/java-archive for .jar. Prefer a desktop download and USB transfer
  on phones with obsolete trust stores. Do not suggest bypassing certificate checks.
- The npm tarball can be installed locally using npm install -g ./t3berry-0.2.0.tgz.
  Confirm ownership of the chosen registry name before a public npm release.
  The build workflow only produces artifacts. It has no publishing permission.
