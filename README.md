# YouTube to MP3 & MP4

A local YouTube video and Shorts downloader for MP3 audio or MP4 video. The page talks to a server running on your own computer, which fetches the selected video directly with yt-dlp and converts it locally with FFmpeg. No third-party conversion service is used.

## Run on Windows

1. Install Python 3.10 or newer, with Python available on PATH.
2. Double-click `Setup.bat` once to install the local dependencies. Internet is required.
3. Double-click `Start.bat`. The page opens in your browser. Keep its terminal window open while using it.
4. Paste a YouTube video or Shorts URL, select MP3 or MP4, and choose **Download**.

Downloads are prepared in a temporary folder and delivered through the browser; closing the server removes its temporary files. Your browser controls the final download location. If YouTube changes its delivery, run `Setup.bat` to update yt-dlp. Some private, restricted, DRM-protected, or unavailable videos may not work.

