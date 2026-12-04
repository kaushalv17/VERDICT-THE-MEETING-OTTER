# VERDICT hackathon demonstration

This is an attended, consent-based prototype. The external meeting client is operated by a person; VERDICT does not autonomously join, verify a roster or leave the external meeting. A participant's companion name is self-declared. The script below is synthetic rehearsal content, not a benchmark or a claim that live inference has succeeded.

## Before the demonstration

Use a Windows host with the existing project environment, models, supported browser and working audio. Participants need browsers on devices that can reach the host's private network address. Wi-Fi client isolation, firewall rules or different networks may prevent connections; do not disable the firewall. Keep the administrative service on loopback. For sensitive meetings use an appropriately trusted HTTPS certificate; LAN HTTP is unencrypted and suitable only for non-sensitive demonstration content on a trusted network. Application-level private Q&A is not network encryption, and the local administrator can access stored data.

In a PowerShell window:

```powershell
cd 'C:\Users\DELL\Desktop\THE OTTER_MEETING BOT\verdict'
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\run.ps1
```

Open `http://127.0.0.1:8000/` on the host. In another PowerShell window in the same directory, list assigned addresses and substitute the host's actual RFC1918 address in the second command:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress,InterfaceAlias
.\scripts\companion.ps1 -LanAddress 192.168.1.42
```

`192.168.1.42` is an example, not a discovered address. Use the exact address printed by the script; a `127.0.0.1` invitation only works on the host. For same-computer testing use `.\scripts\companion.ps1` instead. With an existing trusted certificate valid for the chosen address, use `.\scripts\companion.ps1 -LanAddress 192.168.1.42 -CertFile 'C:\path\cert.pem' -KeyFile 'C:\path\key.pem'` and use the printed HTTPS origin. Do not bypass browser certificate checks. If `VERDICT_DATA_DIR` is customized, set the same value in every service window before launching.

For read-only snapshots, start a third window with `.\scripts\share.ps1` for this computer or `.\scripts\share.ps1 -LanAddress 192.168.1.42` with the actual host address for a private LAN. The snapshot service's LAN mode is HTTP and unencrypted. Stop each service with Ctrl+C.

## Attended meeting and capture

1. On the landing page choose **Start a meeting**. Expand **Join an external meeting (attended)**, enter a supported HTTPS meeting link and choose **Validate meeting link** and **Open external meeting**.
2. In the official provider client, authenticate normally with an approved VERDICT participant account, request admission and have the meeting host admit it. Keep its microphone and camera muted to avoid feedback. VERDICT cannot verify admission; the operator confirms it. Stop recording does not remove the external participant: leave separately in the provider client.
3. Notify attendees and obtain appropriate authorization. Check the operator admission and notice boxes, select **Shared browser tab**, confirm recording consent and select **Start recording**. In the browser picker select the actual meeting tab and enable tab audio. Verify audio activity and the displayed actual recognition state; saved audio alone does not imply live transcription. A denied engine may leave audio-only recording.
4. Under **Participant companion**, confirm authorization and notice, then enable access. Enter the companion service origin printed by the LAN script, an intended name and the desired history scope. Default **From opening the assistant** excludes earlier discussion. Select **Full meeting** only if the host explicitly authorizes earlier content. Create a one-time 60-minute invitation and privately send its link to that person. Repeat for each participant. On another device open its own link, enter a name and redeem. The token disappears from the visible URL; refreshing the same tab restores the participant session.

## Rehearsal script

For an isolated, disposable synthetic backup exercise, run `.\.venv311\Scripts\python.exe -m pytest server\tests\test_integrated_review.py::test_live_companion_to_review_and_revoked_snapshot -q -p no:cacheprovider`. This creates a temporary fixture meeting and manually supplied review events, exercises services in-process, and does not create a meeting in the normal library or perform live inference. It is an automated backup check, not a substitute for a real-device demonstration.

Use three consenting fictional roles, not actual private material:

* Aman: “We have decided to use PostgreSQL as our primary database.”
* Priya: “I can complete the API integration by Friday.”
* Karan: “Could we move the deadline to Monday so we have enough time for testing?”
* Priya: “Agreed. I will deliver the integration by Monday.”

Invite a late attendee with explicitly authorized **Full meeting** scope after the first statements. Ask **Catch me up** with the before-opening range. The timestamp is when the assistant opened, not when the participant joined the external call. Ask another participant a different private question, then verify each device shows only its own question history. Inspect timestamped source excerpts and coverage notices. Answers are extractive excerpts, not Qwen-generated interpretations or reviewed records. If live transcript is unavailable, the companion must say so; do not substitute the illustrative landing-page animation or fabricated answers.

## Stop, review and share

Choose **Stop and save**, then manually leave the external meeting. Companion access closes on stop. Open the saved meeting and allow the existing refinement and intelligence stages to run only when admitted; inspect their status and retry explicitly if needed. In Review Queue check source evidence, decision, owner and the Friday-to-Monday change; correct or reject unsupported candidates and explicitly approve only supported records. Inspect Decision Ledger, Commitment Center and Closure Audit. These stages may be unavailable when models are not admitted and are not guaranteed to reconstruct the script correctly.

In the meeting view choose **Share notes and export** after approving eligible material. Enter the actual LAN address if needed, choose expiry and whether to include quotations, and create the link. Open it through the separate snapshot service. Private companion questions are not part of the shared snapshot.

## Safe fallback

If the external client or tab audio fails, stop and explain the limitation; use a separately authorized microphone-only conversation if appropriate. If recognition is unavailable, retain audio and later use the existing review/refinement recovery; do not pretend live answers exist. If the network prevents access, demonstrate the restricted companion on the host using its loopback service and clearly state that cross-device connectivity has not been established. Never relax admission safeguards or repeatedly launch a blocked model.

For later hardware acceptance, use the sequential Qwen evaluation commands in [FINAL_ACCEPTANCE.md](FINAL_ACCEPTANCE.md) and the independent two-speaker commands in [DIARIZATION.md](DIARIZATION.md), only after the existing resource admission permits. For actual latency, select the meeting in Engineering Lab and report its observed sample counts and measurements; decoder timings are not end-to-end latency. To check offline behavior, use an appropriately prepared isolated network environment and the already installed local models, then run authorized capture, transcription, review and retrieval; report any unavailable stage rather than assuming it works. Do not disconnect a network shared with others without their authorization.

## Optional cloud demonstration

In a private PowerShell session run `$env:DEEPGRAM_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Deepgram API key' -AsSecureString)).Password`, then `.\scripts\run.ps1`. Select Deepgram Nova-3, confirm participant and cloud consent, and check that the actual engine reports Deepgram after connecting. Explain usage-based billing and that each selected audio source is a separate stream. Stop and review the transcript and candidate evidence. For saved audio, use Cloud refine only after separately authorizing the paid upload. Live cloud recognition is unverified until tested with a real key; keep a local engine available as a fallback.
