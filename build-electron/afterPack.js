// 打好的 exe 上写图标和版本信息。
//
// 为什么不交给 electron-builder 自己做：它这一步要用 winCodeSign 那个工具包，
// 包里带着 macOS 的符号链接，没管理员权限的 Windows 上解压会失败。
// 我们只用到 rcedit 一个 exe，索性放一份在 tools/ 里，自己调。

const { execFileSync } = require("child_process");
const path = require("path");
const fs = require("fs");

const VERSION_INFO = {
  ProductName: "纸团",
  FileDescription: "纸团 · 桌面小精灵",
  CompanyName: "rubbish.argjiemi.cn",
  LegalCopyright: "Copyright © 2026 rubbish.argjiemi.cn",
  OriginalFilename: "纸团.exe",
};

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== "win32") return;

  const projectDir = context.packager.projectDir;
  const exe = path.join(context.appOutDir, `${context.packager.appInfo.productFilename}.exe`);
  const rcedit = path.join(projectDir, "tools", "rcedit-x64.exe");
  const icon = path.join(projectDir, "assets", "icon.ico");

  if (!fs.existsSync(exe)) {
    console.log(`[afterPack] 没找到 ${exe}，跳过`);
    return;
  }
  if (!fs.existsSync(rcedit)) {
    console.log("[afterPack] tools/rcedit-x64.exe 不在，图标就用 Electron 默认的");
    return;
  }

  const version = context.packager.appInfo.version;
  const args = [
    exe,
    "--set-icon",
    icon,
    "--set-file-version",
    version,
    "--set-product-version",
    version,
  ];
  for (const [key, value] of Object.entries(VERSION_INFO)) {
    args.push("--set-version-string", key, value);
  }

  try {
    execFileSync(rcedit, args, { stdio: "inherit" });
    console.log(`[afterPack] 图标和版本信息写好了：${path.basename(exe)} ${version}`);
  } catch (err) {
    console.log(`[afterPack] 写图标失败（不影响能不能跑）：${err.message}`);
  }
};