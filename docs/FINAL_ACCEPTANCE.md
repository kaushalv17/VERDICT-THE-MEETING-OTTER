# VERDICT consolidated acceptance checklist

This is a test plan, not a record that these tests have passed. Run it only with consenting participants and suitable resources. Keep a previously recorded real meeting available as a clearly labelled fallback; never present fixtures as live inference.

## Launch and sharing

From the project root:

```powershell
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\run.ps1
```

In a second PowerShell window, use `.\scripts\share.ps1` for same-device sharing. For explicit LAN sharing, first find the private IPv4 address assigned to the intended interface with `Get-NetIPAddress -AddressFamily IPv4`, then start only the restricted sharing service with:

```powershell
.\scripts\share.ps1 -LanAddress 192.168.1.42
```

Replace the example with the actual private IPv4 address; the script validates that it is assigned locally. The admin application stays on loopback. Enter the same address in the meeting share controls. HTTP shares are unencrypted on the selected network; anyone holding the link can read its snapshot until expiry or revocation. Do not use public networks or bind administrative APIs to LAN. No firewall rules are changed automatically. If necessary, an administrator can add a narrowly scoped rule on a Windows Private network only:

```powershell
New-NetFirewallRule -DisplayName 'VERDICT read-only sharing' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -Profile Private -RemoteAddress LocalSubnet
```

Remove that rule after testing if it is no longer needed using `Remove-NetFirewallRule -DisplayName 'VERDICT read-only sharing'` in an elevated PowerShell. Do not disable the firewall. A URL with 127.0.0.1 cannot work from another device.

## Recording and processing

1. In Chrome, open the local application, create a meeting with a clear title, select microphone and shared browser tab, obtain participant consent, and enable tab audio in the picker. Speak a genuine two-person conversation with an explicit decision, a proposed alternative, an assignment without personal acceptance, and a later owner or deadline change. Repeat the capture in Edge.
2. Check audio levels and live transcript, confirm microphone and tab channel labels do not claim speaker identity, and record actual capture-to-browser display and stabilization timing using external synchronized measurement. Engineering Lab provides sampled audio-clock-to-paint-opportunity estimates, browser send-to-ack round trips, journal timing and Whisper decode/queue samples. Audio-clock estimates exclude device latency and depend on ASR timestamps and browser scheduling; they do not prove actual word stabilization latency. Do not infer latency from update interval. Verify target <2 seconds only if measured.
3. Stop and Save. Confirm navigation to the saved meeting, playable audio for each recorded channel, actual processing states, and a refined transcript revision. Check words, timestamps, tail speech and pauses against saved audio. Check a browser refresh interruption separately and verify only acknowledged audio is claimed preserved.
4. With optional models installed as in `docs/DIARIZATION.md`, select Analyze speakers offline on a stopped meeting of under ten minutes per channel. Inspect anonymous clusters against the saved two-person audio and correct misattributions. Verify overlap and unknown-speaker behavior; measure confusion and missed speech. No accuracy target is currently verified.
5. Inspect generated candidates and the draft summary. Compare each with the actual source, check that proposals and assignments do not claim acceptance, correct/reject errors, and explicitly approve only what is supported. Check that notes generation failures show actionable state and that audio remains available.

## Review, audit and history

6. Inspect source quotations and play from each source timestamp. Check revision history and the immutable source transcript. Review a commitment, link a genuine owner/deadline candidate, and confirm old values remain in history. Restore a prior state as a labelled manual correction and verify acceptance is unknown after an owner change.
7. Review two decisions from different meetings. Link a replacing decision only when its evidence supports the relationship, and verify both versions and their source meetings remain accessible. Change a source transcript and verify stale warnings.
8. Inspect closure states and missing owner/deadline, unresolved proposal and unreviewed-candidate issues. Empty extraction must not be represented as clean analysis. Use Ctrl+K to search for a title, transcript phrase, decision and commitment. Use Historical sources to submit a question and inspect the returned records and source evidence. The optional local model selects exact retrieved excerpts, and invalid quotations are rejected. It is an extractive selection rather than unrestricted synthesis; semantic correctness still requires review.

## Sharing, export and diagnostics

9. Approve a summary, create a scoped share, optionally authorize evidence quotations, and open its one-time-displayed link in another browser window. Check scope, no audio or other meeting access, expiry and revocation. For LAN testing, open the configured private-address link on a second device on the same network and record the observed result; this has not yet been verified.
10. Download Markdown and JSON, inspect review labels and source scope, and use the browser print function if required. Verify an old or modified transcript does not silently reuse a newer summary. Open Engineering Lab and verify stored frames and persisted job states; unknown metrics must remain unavailable.
11. Disconnect the internet while leaving local services and installed models available; verify recording, local processing and same-device share as hardware permits. Run `./scripts/check.ps1` and `npm run build --prefix apps/frontend -- --configLoader runner`. Independently run the existing semantic benchmark with the installed model and manually adjudicate the report; tests using mock model responses are not genuine model acceptance.

The current application does not yet provide a complete historical-question synthesis, reliable measured latency, fully supervised journal replay, a complete organizational memory graph, or proven semantic extraction accuracy. Keep these omissions visible in any demonstration.


## Automated readiness entry point

Run `.\scripts\acceptance.ps1` for installed-file checks, local Ollama availability, automated tests and a production frontend build. Add `-RunInference` only when explicitly choosing to run the real semantic fixture benchmark; it uses the existing admission safeguard and writes sensitive results under ignored `data/`. PASS and FAIL report actual checks, BLOCKED reports missing requirements, and UNTESTED remains unverified. The script does not download models or change services/firewall settings. See `docs/MODEL_COMPARISON.md` for an optional controlled Qwen comparison and `docs/DEMONSTRATION.md` for a real-meeting script.

For saved-audio transcript scoring, prepare a JSON manifest containing `samples`, each with `id`, manually authored `reference`, saved `hypothesis`, and optional `terms` categories. Run `.\.venv311\Scripts\python.exe bench\score_meetings.py <manifest.json> --output data\asr_score.json`. This measures WER/CER, one optimal word edit alignment, repeated adjacent words and lexical terms. Boundary, silence and actual browser timing require independently labelled evidence and are explicitly unavailable in this score.
