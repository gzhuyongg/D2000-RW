# -*- coding: utf-8 -*-
"""把当前最新源码打包到一个【全新】的 dist_SiTNN 目录。

约定（2026-11-25 起，用户明确要求「下次更新软件，建新目录」）：
  - 每次软件更新都新建交付目录，不再覆盖 dist_SiT21。
  - 目录按序号递增：dist_SiT22, dist_SiT23, ...（自动取当前最大序号 +1）。
  - 对应交付包：SiT_register_RW_Exe_SiTNN.zip /
    SiT_register_RW_Source_SiTNN.zip / SiT_register_RW_SiTNN.zip
    （最后一个与 Exe 包同内容，避免拿错旧包）。
  - 最新源码始终是 D2000-RW/main.py + ftdi_smbus.py；spec 固定 _build_v21.spec
    （文件名是历史名，与输出目录序号无关，不要改成 v22）。
  - dist_SiT21 保留为「覆盖式」时代的归档基线，不再改动。

用法：
  .venv/Scripts/python.exe build_latest.py              # 自动用下一个新序号
  .venv/Scripts/python.exe build_latest.py --dry-run    # 只预览将使用的目录，不创建
  .venv/Scripts/python.exe build_latest.py --out dist_SiT30
  .venv/Scripts/python.exe build_latest.py --out dist_SiT22 --force  # 已存在时覆盖
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

SPEC = "_build_v21.spec"
EXE_SUBDIR = "SiT_register_RW"
# PyInstaller 的 COLLECT 会先删掉整个输出子目录再重建，SPEC 之外的交付附件
# 会被冲掉，所以构建完成后必须补回去。
EXTRAS = ["README.md", "check_ftdi_driver.ps1", "install_driver.bat"]


def next_dist_name():
    """扫描已有 dist_SiTNN 目录，返回下一个未使用的名字。"""
    nums = []
    for name in os.listdir(HERE):
        if re.fullmatch(r"dist_SiT\d+", name) and os.path.isdir(os.path.join(HERE, name)):
            nums.append(int(name[len("dist_SiT"):]))
    return "dist_SiT%d" % (max(nums) + 1 if nums else 1)


def main():
    ap = argparse.ArgumentParser(description="构建到一个新的 dist_SiTNN 目录")
    ap.add_argument("--out", help="显式指定输出目录名（默认自动取下一个序号）")
    ap.add_argument("--force", action="store_true", help="目标目录已存在时仍允许覆盖")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不实际构建")
    args = ap.parse_args()

    dist = args.out or next_dist_name()
    m = re.search(r"(\d+)$", dist)
    tag = m.group(1) if m else dist.replace("dist_", "")
    work = "build_SiT%s" % tag
    target = os.path.join(HERE, dist, EXE_SUBDIR)

    print("输出目录（新建）:", os.path.join(HERE, dist))
    print("交付 exe       :", os.path.join(target, "SiT_register_RW.exe"))
    print("交付 zip 建议  : SiT_register_RW_Exe_SiT%s.zip / "
          "SiT_register_RW_Source_SiT%s.zip" % (tag, tag))
    print("中间产物目录   :", work)
    if args.dry_run:
        print("--dry-run: 未创建任何目录、未执行构建")
        return 0

    if os.path.exists(os.path.join(HERE, dist)) and not args.force:
        print("错误: 目录已存在 -> %s" % os.path.join(HERE, dist))
        print("      这是「建新目录」模式，拒绝覆盖已有交付；请换一个 --out 或加 --force。")
        return 2

    cmd = [
        sys.executable, "-m", "PyInstaller",
        SPEC,
        "--distpath", dist,
        "--workpath", work,
        "--noconfirm",
    ]
    print("构建:", " ".join(cmd))
    rc = subprocess.call(cmd)
    if rc != 0:
        return rc

    if os.path.isdir(target):
        for name in EXTRAS:
            src = os.path.join(HERE, name)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(target, name))
                print("补回交付附件:", os.path.join(target, name))
            else:
                print("警告: 缺少交付附件", src)

        # FTDI 驱动带 WHQL 数字签名，CAT 校验的是文件哈希。绝不能放进 spec 的
        # datas / 经 UPX 处理，否则签名失效、pnputil 会拒绝安装。这里原样复制。
        drv_src = os.path.join(HERE, "driver")
        drv_dst = os.path.join(target, "driver")
        if os.path.isdir(drv_src):
            if os.path.exists(drv_dst):
                shutil.rmtree(drv_dst)
            shutil.copytree(drv_src, drv_dst)
            print("原样复制驱动目录:", drv_dst)
        else:
            print("警告: 缺少驱动目录", drv_src)
    else:
        print("警告: 未找到输出目录", target)

    print("完成:", os.path.join(HERE, dist))
    return 0


if __name__ == "__main__":
    sys.exit(main())
