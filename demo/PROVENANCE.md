# Original synthetic fixtures

Generated locally on 2026-10-30 by tools/make_demo.py. Corridor, figure, door and zero-based frame labels are original Qt drawings. Quiet 220 Hz reference tone and guide click are synthesized. No downloaded footage, music or private media. Installed Windows fonts are used for rendering only, not redistributed. An initial offscreen render lacked font discovery; that generation is preserved in evidence/prior_fixture_generation and is not the demo. Current fixtures explicitly load installed fonts.

Arrival: 60 s at 24 fps. Fractional fixtures: 30000/1001 MOV and 24000/1001 MP4. Offset MOV: first PTS 5 s, source timecode 01:00:00;00. variable_rate.mp4 deliberately fails CFR admission.

SHA-256:

- arrival_24.mp4: 6e9c12321cbeed8a7a3b18b4ca957142da79b2158756c1d90bbe76f6caa1e17c
- arrival_24_silent.mp4: 53fd7ff411d5a954a606fbde8a5e5eb975039d84972151f68dcd5e1dcc66e866
- click.wav: 7fb69529ae26507fb08bbd144b337d3249481b01770b442309d452f752349283
- fractional_23976.mp4: fccee76b63344a3e5fcef37e2d2e285f9b3099e26bb9998f8d04a6f3fde681d4
- fractional_2997.mov: 69e55aa1c1796195640427b8ed28426c0fbdc2c74b6df828c896022493239f95
- offset_2997.mov: 82fae8cbe3ab6b16421154afce4fb7ba3e18aea94bb56be58c230d0b5f5fd9de
- The Arrival.filmcue: 1da650a89d59163dc6fa8e914f2a723da2fa593e44931fc96d6acf8e5bc6b2a2
- variable_rate.mp4: cc428cc8c68416ec794d519c4cadcc4e1a51aa7e0c633795620e6ad0dacc73a1

Optional `Visual Cues.filmcue` was created by `tools/make_visual_demo.py`, enabling marker-linked streamers/punches over the same unchanged Arrival media. SHA-256: c9ff1e5331fa06de1ebf409c54529e8c9898d2a2b08d880f3aa1bd843ce13d9a. The original project remains unchanged.

Four original guide tones added 2026-10-31 by `tools/make_clicks.py`: mono 48 kHz / 16-bit PCM, smoothly attacked and decaying sine waves lasting 14–32 ms. Frequencies are 1800/1400/1000/700 Hz for downbeat/group/beat/subdivision. The earlier click.wav and scene media are retained unchanged.

- click_downbeat.wav: fdc128d5c0eb657f9c25c2d6396f5efd9e43f118badd7bb66535e1b2d4cd8d07
- click_group.wav: 653b108d42b68c7e91294352a0dd1e4dff3ba49b89702cf9a24d3ea73ecbc15f
- click_beat.wav: 76396418dae0f784f25b3dda7c86e3ad8c5f3a8d5b0ff78c1759dc9eaef23ba5
- click_subdivision.wav: f4d834416014dc9d45454de043cc320d0d9291a103d19302ffdb6e4e046b1f8f


Musical Time.filmcue (2026-10-31): new project referencing the existing original synthetic Arrival scene. 6/8 at120 quarter-note BPM; example ritardando6–9s, accelerando12–15s, fermata18–21s (one held quarter note at20BPM). Selected map is saved. Beat-linked punches use two dotted-quarter pulses per fullbar. Markers are free-timed examples, not locked scoring constraints. No new media or third-party content.

Manual Overrides.filmcue was generated on October 31, 2026 by tools/make_manual_demo.py using the existing original arrival_24.mp4 fixture. It adds four synthetic timing markers and two manual rules; no new audiovisual source or owner project was used. The lock at 90 BPM between seconds 2 and 4 is preserved while surrounding 120/150 BPM intervals satisfy required downbeats. The generator refuses to overwrite an existing example.
Mood and subtext annotations were added to the same working Manual Overrides example for the owner's requested preview glow: Unease/Suspicion, Fear/Being followed, Wonder/A hidden truth, Joy/Relief. These narrative edits preserve its selected tempo map.
The example uses an explicit 0.1-frame hit tolerance for MIDI integer-tempo rounding at 90 BPM. Its rational map still hits every marker exactly and holds the manual BPM exactly; tests/test_manual_demo.py verifies both the fit and successful exported rounding report.
