没问题，这是为您准备的完整 `README.md` 文件内容。您可以直接点击右上角的“复制”按钮，然后将其保存为项目根目录下的 `README.md` 文件。

```markdown
# Docx 转 Beamer 智能工具 (DocxToBeamer)

这是一个全自动将 Word 文档 (.docx) 转换为 LaTeX Beamer 演示文稿 (.pdf) 的桌面应用程序。它集成了 Pandoc 和 XeLaTeX 的处理流程，支持 GUI 操作、自定义 Config、公式自动切割、智能排版以及全平台打包。

---

## 🛠️ 1. 环境准备 (核心依赖)

**本软件依赖系统中的 Pandoc 和 LaTeX 环境。** 在运行或编译源码前，请确保电脑上已安装以下工具。

### 🍎 macOS 用户
打开终端 (Terminal)，逐行执行以下命令：

```bash
# 1. 安装 Pandoc (文档转换核心)
brew install pandoc

# 2. 安装 TinyTeX (轻量级 LaTeX 环境)
curl -L [https://yihui.org/tinytex/install-unx.sh](https://yihui.org/tinytex/install-unx.sh) | sh

# 3. 安装必要的 LaTeX 宏包 (防止编译报错)
~/Library/TinyTeX/bin/universal-darwin/tlmgr install ctex beamer pgf plots caption cleveref adjustbox geometry booktabs

```

### 🪟 Windows 用户

1. **安装 Pandoc**: [下载地址](https://pandoc.org/installing.html) 或在 PowerShell 运行 `winget install JohnMacFarlane.Pandoc`。
2. **安装 TinyTeX**: 以**管理员身份**打开 PowerShell，运行：
```powershell
iwr -useb yihui.org/tinytex/install-bin-windows.bat | iex

```


3. **安装宏包**: 重新打开 PowerShell，运行：
```powershell
tlmgr install ctex beamer pgf plots caption cleveref adjustbox geometry booktabs

```



---

## 🐍 2. Python 开发环境搭建

如果您是开发者或需要从源码运行，请按照以下步骤配置 Python 环境。

### 2.1 创建并激活虚拟环境

**macOS / Linux:**

```bash
cd /您的/项目/路径
python3 -m venv venv
source venv/bin/activate

```

**Windows:**

```powershell
cd \您的\项目\路径
python -m venv venv
.\venv\Scripts\activate

```

### 2.2 安装依赖库

确保虚拟环境已激活（命令行前有 `(venv)` 标识），然后运行：

```bash
# 基础运行依赖
pip install customtkinter

# 打包工具依赖 (如果需要打包)
pip install pyinstaller py2app Pillow

```

---

## 🚀 3. 如何运行

在虚拟环境激活状态下，运行主程序：

```bash
python main.py

```

---

## 📦 4. 打包发布指南

将 Python 脚本打包为独立的可执行文件（.app 或 .exe）。

### 🍎 打包为 macOS 应用 (.app)

1. 确保项目根目录下有 `setup.py` 文件。
2. (可选) 准备一个 `icon.icns` 图标文件放在根目录。
3. 在终端执行：

```bash
# 清理旧构建
rm -rf dist build

# 开始打包
python setup.py py2app

```

4. 打包完成后，在 `dist/` 文件夹中找到 **DocxToBeamer.app**。

### 🪟 打包为 Windows 应用 (.exe)

1. (可选) 准备一个 `icon.ico` 图标文件放在根目录。
2. 在终端执行：

```bash
pyinstaller --noconfirm --onefile --windowed --name "DocxToBeamer" --hidden-import "customtkinter" --icon "icon.ico" main.py

```

3. 打包完成后，在 `dist/` 文件夹中找到 **DocxToBeamer.exe**。

---

## ❓ 常见问题排查 (Troubleshooting)

### Q1: 提示 "xelatex command not found"?

**原因**: 系统环境变量中没有找到 LaTeX 编译器。
**解决**:

* 确保已经安装了 TinyTeX。
* **macOS**: 尝试重启终端或电脑。如果是在 GUI 中运行，确保打包时系统路径被正确继承，或者手动将 `/Users/用户名/Library/TinyTeX/bin/...` 添加到 PATH。
* **Windows**: 重新运行 `refreshenv` 或重启电脑。

### Q2: macOS 打开 App 提示“文件已损坏”或“无法打开”?

**原因**: 个人开发者未签名的应用会被 macOS 安全机制拦截。
**解决**:
打开终端，运行以下命令（注意命令最后有一个空格）：

```bash
sudo xattr -cr /path/to/DocxToBeamer.app

```

然后即可正常打开。

### Q3: 打包时图标报错?

**原因**: 图标格式不正确。
**解决**:

* **macOS** 必须使用 `.icns` 格式。
* **Windows** 必须使用 `.ico` 格式。
* 如果不想折腾图标，请在 `setup.py` 或打包命令中删除图标相关的参数。

---

## 📂 项目结构

```text
DocxToSlide/
├── main.py              # 主程序入口 (GUI & 逻辑)
├── setup.py             # macOS py2app 打包配置
├── config.tex           # (可选) 默认使用的 LaTeX 导言区模板
├── icon.icns            # macOS 图标源文件
├── icon.ico             # Windows 图标源文件
├── README.md            # 说明文档
└── venv/                # Python 虚拟环境 (不应提交到 Git)

```

```

```