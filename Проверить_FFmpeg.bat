@echo off
chcp 65001 >nul
echo === Проверка FFmpeg ===
where ffmpeg
where ffprobe
ffmpeg -hide_banner -version
ffprobe -hide_banner -version
echo.
echo === Наличие программных кодировщиков ===
ffmpeg -hide_banner -encoders | findstr /i "libaom-av1 libx265 libx264 mpeg2video"
echo.
pause
