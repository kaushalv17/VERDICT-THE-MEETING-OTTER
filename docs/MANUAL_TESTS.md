# Browser capture checks — not yet performed

Only run after increasing available RAM above the ASR startup guard and checking the workspace has disk space. Use consenting participants. Record browser version and result; do not mark pass based on the scripted replay.

1. Start `./scripts/run.ps1`, open `http://127.0.0.1:8000` in desktop Chrome. Enable microphone and consent. Start, permit microphone, speak an agreed short phrase, confirm the meter moves and genuine text appears. Stop; check the saved status and transcript. Record the result and any errors. Current UI has no meeting library or playback, so persistence must currently be inspected in SQLite.
2. In Chrome, open a tab with audio. Select only shared tab audio in the studio, consent, start, choose that tab and select the audio-sharing option. Verify the tab meter and separately labelled transcript. Repeat without sharing audio and verify the explicit missing-audio message.
3. Repeat both cases in desktop Edge. Also try both channels concurrently with headphones and verify each source is labelled as a channel, not a person's identity. Test browser stop-sharing, mic unplug and page reload; these lifecycle cases are not fully implemented and must not be claimed as passing.
4. With insufficient RAM, verify an explicit ASR-unavailable message appears and audio ACKs continue. After stop verify incomplete transcript status. No current test proves crash recovery, offline functionality or transcript completeness.
