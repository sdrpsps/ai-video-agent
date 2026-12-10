import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";

function firstLine(command, args) {
  const result = spawnSync(command, args, { encoding: "utf8" });
  if (result.status !== 0) {
    throw new Error(`${command} 探测失败：${result.error?.message || result.stderr || result.stdout}`);
  }
  return result.stdout.trim().split("\n")[0];
}

const gsapAsset = "/opt/course-assets/gsap.min.js";
if (!existsSync(gsapAsset)) {
  throw new Error(`冻结版 GSAP 资产不存在：${gsapAsset}`);
}

console.log(
  JSON.stringify(
    {
      ok: true,
      cwd: process.cwd(),
      node: process.version,
      hyperframes: firstLine("hyperframes", ["--version"]),
      chromium: firstLine("chromium", ["--version"]),
      ffmpeg: firstLine("ffmpeg", ["-version"]),
      gsapAsset,
    },
    null,
    2,
  ),
);
