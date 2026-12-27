# FrameLog

A Windows desktop app for **manual QA**. Capture a defect, annotate the evidence, track what happened on each build and export a report in English or Simplified Chinese.

[Quick start / 快速入门](QUICKSTART.md) · [Download source](https://github.com/A-Singleman/framelog/archive/refs/heads/main.zip) · [Project site](https://asingleman.top/#projects) · [License](LICENSE)

![A sample issue with an annotated screenshot, retest history and build details](FrameLog.png)

## When is a fix verified?

Suppose an Android app displays `0042` correctly in portrait but drops the zeros in landscape. A portrait-only retest can miss that bug. FrameLog keeps the original evidence and the conditions for each retest together so you can check both orientations on the intended build.

You operate the app or website under test. FrameLog helps you document the results, compare screenshots and review the evidence before sharing it. It does not crawl websites or discover bugs automatically.

## Run on Windows

Use Windows x64 and 64-bit Python 3.12 with pip and the Python launcher. Extract the entire source archive first. Open **Start.cmd** or run the following in PowerShell from the extracted folder.

```powershell
.\Start.cmd --workspace .\trial
```

First launch creates a project-local Python environment and downloads the pinned dependencies. After setup, the core workflow works offline. Use a fresh directory for a trial. The globe switches between English and 简体中文.

1. Create a project and drop a screenshot onto the canvas. For Android capture, provide a trusted Android Debug Bridge (ADB) installation and an authorized device or emulator.
2. Record the build, environment, steps and actual result. Mark the relevant area and redact private details.
3. Add each retest with its own build and conditions. Review the timeline before signing off.
4. Preview the client report, management summary and selected attachments. Check every image and the recipient before sharing.

**Privacy** — Workspaces store unencrypted originals. Keep them outside shared folders and public repositories. The Ignore tool affects image comparison only. Use Redact to cover sensitive information and review the exported files manually.

## Test and build

```powershell
.\Check.cmd
.\Build.cmd
```

Check runs the main unit and UI regression suite with synthetic fixtures in Qt offscreen mode. Build runs the checks and uses PyInstaller to produce a portable Windows directory and ZIP under `dist`. Keep the entire output folder together. The Android SDK and ADB are separate. This is a release candidate. Back up existing workspaces before trying it.

## 简体中文

FrameLog 是一款 Windows 手动测试记录工具，支持桌面截图、Android 取证、标注与遮挡、按版本和屏幕方向复测，以及导出中英文 PDF 报告和证据包。测试人员负责操作被测产品、判断结果及核对隐私。软件不会自动扫描网站或寻找缺陷。

安装 64 位 Python 3.12 后，完整解压源码并双击 **Start.cmd**。首次启动需要联网安装依赖。点击地球图标可切换中文。工作区保留未加密原图，请勿公开上传。详见[快速入门](QUICKSTART.md)。

## License

FrameLog 0.2.0-rc19 is available under the [Apache License 2.0](LICENSE). Third-party components retain their own licenses. See [NOTICE](NOTICE) before redistributing a build.
