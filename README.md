# YouTube to MP3 & MP4 Converter

Convert a YouTube video or Short to MP3 audio or MP4 video with a Windows app that runs on your computer. Paste a link, choose a format, and download the file.

The app connects directly to YouTube using yt-dlp and converts files locally with FFmpeg. It does not use a third-party conversion service.

## Features

- Convert YouTube videos and Shorts to MP3 audio or MP4 video
- Run the converter on your own Windows computer
- Download the finished file through your browser

## Requirements

- Windows and Python 3.10 or newer, with Python available on PATH
- An internet connection to install dependencies and retrieve videos

## Installation

1. Download this repository to your computer.
2. Double-click `Setup.bat` to install yt-dlp and FFmpeg locally.
3. Double-click `Start.bat` to open the converter in your browser. Keep its terminal window open while using it.

## Convert a YouTube video or Short

1. Copy the YouTube video or Shorts link.
2. Paste it into the converter and select **MP3** for audio or **MP4** for video.
3. Select **Download**. Your browser saves the finished file to its usual download location.

## Troubleshooting

- **The converter does not start:** Check that Python is installed and available on PATH, then run `Setup.bat` again.
- **A download fails:** Check that the video is available. Private, restricted, DRM-protected, or unavailable videos may not work. Run `Setup.bat` to update yt-dlp if YouTube changes its delivery.

Files are prepared in a temporary folder on your computer. Closing the server removes its temporary files; files downloaded by your browser remain in your browser's download location.

## Frequently asked questions

### Can I convert YouTube Shorts to MP3 or MP4?

Yes. Paste a YouTube Shorts link, then choose MP3 for audio or MP4 for video.

### Does the converter run in the browser?

The interface opens in a browser, and the download and conversion run on your Windows computer through the local server started by `Start.bat`.

### Where are my downloaded files?

Your browser saves the finished file to its usual download location. Temporary processing files are removed when the server closes.
