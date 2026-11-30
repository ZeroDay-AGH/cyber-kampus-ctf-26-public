# Captcha – writeup

## Overview

The page imitates a captcha check. Clicking it opens
a popup with a video and an answer field. There are 7 videos per round, each hiding 6 characters, and the whole
round has to fit in 3 seconds.
The videos use the [Ghost Font](https://www.mixfont.com/ghost-font), where text only shows up in motion. There are 30 different videos from which 7 are chosen randomly for each session.

1. `POST /api/new` returns the round `id` and a list of 7 URLs of the form `/v/<id>/<token>`. The clock starts here.
2. `POST /api/submit` with `{"id": ..., "answers": [...]}` returns the flag or a message such as
   `Tasks completed: 3/7`.

The tokens in the URLs are `sha256` hashes of the video files. The round `id` is random for every round, but each video always has the same token. Every token can be mapped to an answer.

## Solution
1. Open rounds, read text from videos and map each token to its answer using e.g. DevTools.

2. Prepare a script which opens a new round, reads the 7 tokens from the response, looks up the answers and submits them.

See solve.py
