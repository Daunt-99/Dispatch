# Landing walkthrough

The landing video explains a complete delivery workflow, rather than panning and zooming an already solved map:

1. Add ten Chicago stops; map pins show the entered order.
2. Choose **Optimize route**; directed OSRM road times feed OR-Tools.
3. Compare **107.5 → 53.8 minutes driving**, a **49.9%** reduction for this measured example.
4. Take the route into Google/Apple Maps or download CSV/GPX.

The three JPEGs here are actual planner captures taken October 5, 2026 (America/Chicago) at the local preview. The result was a successful live OSRM/CP-SAT solve with **Minimum driving verified**, and the export modal states its live-result provenance. Its figures match the [recorded benchmark](../benchmark.md). The movie's comparison text was read from that benchmark during editing; the landing's savings figure continues to read the benchmark at request time. The movie is a fixed recording, not a live or dynamically regenerated result. If the benchmark is replaced, re-record the video to keep its claims aligned.

Only crops, explanatory text, chapter progress and fades were added. No map geometry, stop numbering, result values, solver status, or export choices were fabricated. Before-solve pins are shown without a connecting line. Timing between steps is edited; the movie is not an optimization-latency measurement. Service time is separate from driving time. Navigation apps recalculate routes, and this example does not promise future savings.

The file `app/static/demo-route.mp4` is H.264/yuv420p at 1280×800, 24 fps, about 21 seconds and 585 KiB, with the MP4 index at the start for progressive playback. It has no audio. `demo-route.vtt` supplies optional English captions; the page also gives a visible text description. Controls, muted looping and reduced-motion autoplay handling remain available. The comparison chapter supplies `demo-walkthrough-poster.jpg`; the existing README screenshot is retained.

FFmpeg already installed on the development machine was used for editing; no app or Python dependencies were added. Original screenshot frames are kept here so the recording's provenance is reviewable.
