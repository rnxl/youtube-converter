# YouTube to MP3 & MP4 Converter

A web interface for converting YouTube videos and Shorts to MP3 audio or MP4 video using a self-hosted yt-dlp and FFmpeg backend.

## Use the website

Paste a YouTube video or Shorts link, choose MP3 or MP4, and select **Download**. The server fetches and converts the video; visitors do not need to install anything. Videos are limited to 15 minutes and 100 MB per downloaded stream and completed file. Some videos may be unavailable, restricted, or blocked by YouTube.

## Deploy on Render

The included `render.yaml` configures one Docker web service on the free instance type, using the `pre-release` branch. Connect the repository to Render, create a web service using the Docker runtime, and select the free instance. Render sets `PORT` and `RENDER_EXTERNAL_HOSTNAME` automatically. To use a custom domain, add its bare hostname to the comma-separated `ALLOWED_HOSTS` environment variable in Render and configure that domain there.

The Docker image includes Python, FFmpeg, Node 22, and yt-dlp's default dependencies. The service binds to `0.0.0.0:$PORT`; `/health` is the health check. Each instance keeps jobs and temporary files on its ephemeral disk and removes finished results after 20 minutes. Restarts, redeploys, and free-tier sleep discard unfinished jobs and download links. One instance is required because jobs are held in memory.

The free service sleeps after 15 minutes idle and can take about a minute to wake. Included usage is shared across the Render workspace. If a payment method is attached, usage beyond the included bandwidth or build allowance can incur charges. Consult [Render's current free-tier limits](https://render.com/docs/free) and [outbound bandwidth pricing](https://render.com/docs/outbound-bandwidth).

Public operation is constrained to two concurrent jobs, 20 new jobs per 10 minutes per process, a five-minute conversion timeout, and 100 MB per downloaded stream. These limits are in memory and reset when Render restarts the service; they are not a billing cap or a substitute for durable rate limiting. YouTube may block requests from hosting-provider IP addresses; successful local conversion does not establish that Render can download a video.

## Run locally on Windows

1. Install Python 3.10 or newer, with Python available on PATH.
2. Double-click `Setup.bat` to install dependencies locally. Internet access is required.
3. Double-click `Start.bat` and keep its terminal window open while using the page.

The local page listens only on `127.0.0.1:8765`. Your browser saves finished files to its normal download location. Temporary server files are removed on shutdown.
