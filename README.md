# rahulraoniar-site-audio

Audio editions of the story posts on [rahulraoniar.com](https://www.rahulraoniar.com/blog/).

Each story post is read aloud as a short podcast episode. Every character in the story speaks in their own voice,
and a narrator reads the rest, word for word as the post is published. The Listen player on each post plays the
episode and highlights the text as it is read.

## What is here

- **Episodes:** each one is published as a release of this repo (tag `ep-<post-slug>`), with the MP3 and a full
  transcript.
- **`manifest.json`:** the list of live episodes, which the site reads when it is built.

A new episode goes live on the morning its post is published.

## Checked against the post

Before an episode is published, it is checked against the post: every line is spoken, each by the right speaker,
with no words added or left out and every number kept as written. If a post is later changed, its player is hidden
until the episode is voiced again, so the audio always matches the text on the page.

## Contact

Questions or corrections: [rahulraoniar.com/contact](https://www.rahulraoniar.com/contact/).
