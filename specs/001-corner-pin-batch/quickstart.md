# Quickstart and Acceptance Run

1. Create the environment and install `requirements.txt`; confirm `ffmpeg` and `ffprobe`.
2. Run `python chroma_tv.py`.
3. Enable chroma detection and load `assets/background.png`; confirm 4 zones.
4. Change the selector to 2 and check that only 2 manual zones are created.
5. Detect again, load `video/input.mp4` and review the centered framing.
6. Adjust a corner, move a polygon, rotate it and save the `Principal` profile.
7. Change the video and confirm that the vertices remain.
8. Test the seven transitions and preview the sequence.
9. Render and confirm that only `<video-name>.mp4` exists, with duration and
   audio.
10. Add two videos to the batch, run it and check one subfolder per input.
11. Run `python -m unittest discover -s tests -v`.
