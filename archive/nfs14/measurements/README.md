# Apple M6 observations from November 2026

All numbers below come from the original experiment. No measurements were rerun for the archive. The [November 5 table](m6-nov05.tsv) separates the brief stationary mode checks, stationary endurance observation and recorded-input driving sample. Times are milliseconds unless labeled otherwise.

## What was measured

The November 5 setup used 2× internal scaling, an 8× anisotropy floor, trilinear override off and zero relative LOD bias. The stationary endurance session recorded 3840×2160 internal allocation and 1280×720 presentation. In the four-mode check the mode changed during a single session. The other two rows used SSAA.

* The four static samples were sequential, one 1.8 s window per mode with 108 display intervals each. FPS estimates use the mean display interval. Each separate presentation GPU bucket contains 120 commands. The bucket and interval windows were aligned approximately. Capture-adjacent logs elsewhere contained dropped frames. These windows cannot establish a performance ranking, dynamic shimmer or input latency.
* The stationary observation covered host seconds 352.254–1552.175. Exclusions near diagnostic captures were 410–416, 950–956 and 1530–1536. The car remained stationary at all three checks. Of 70,909 frames, seven lacked valid GPU data and eight lacked a presentation timestamp. Four display intervals exceeded 25 ms. The longest lasted 83.390 ms. The 239 process samples across the full observation gave median and peak RSS of 946.14 and 1076.86 MiB. RSS excludes some graphics allocations. No sustained driving conclusion follows.
* The recorded-input sample used host seconds 350–407 with 372–378 excluded. It covered 3,053 frames and included roadside contact. Later observation showed the car stopped. This is a short driving sample only. For both longer rows the FPS column uses displayed timestamp cadence. Gaps between eligible segments are excluded. Missing GPU bucket values are blank.

Game frame intervals describe start-to-start pacing. Display intervals use native presentation feedback. The game submission and presentation command buffers can overlap, so their GPU percentiles cannot be summed. Discard counts exclude missing timestamps. Full-window visibility and focus were not independently monitored continuously for these three groups.

## Additional observations

A separate short driving session verified encoding of all four modes. Its first full 120-presentation bucket after warm-up measured P50/P95 of 0.128/0.137 ms for off, 0.294/0.302 for SSAA, 0.189/0.203 for FXAA and 0.239/0.251 for SMAA. The road segments differed. These are presentation queue measurements only. Offline compilation checks for 15 of 70 host library assertions failed in the original environment. The historical run used runtime source compilation. Full GUI button coverage, long-duration driving, dynamic video quality, iOS and cross-game validation remained incomplete.

A November 2 same-input check compared a 3840×2160 image reduced to 1280×720 with independent 3×3 RGB block means. Mean absolute channel error fell from 1.9985 to 0.2176 levels and the maximum fell from 141.1111 to 0.4444 with SSAA. This one integer-ratio check measures spatial filtering only. A combined live trial with an intervening fullscreen change was excluded from performance comparisons.

The November 3 replacement driving recording contained 1,622 driving states after 657 menu states. Position drift and inconsistent window focus prevented acceptance of a controlled three-way comparison. No raw controller data accompanies this archive.

The November 1 independent box-filter prototype produced one 60 s route sample at 59.9 FPS. Frame P95/P99/max were 22.02/23.44/89.59 ms with six over-budget frames. GPU P50/P95 were 6.11/6.58 ms. The summary reported three red log lines. This run remains exploratory.
