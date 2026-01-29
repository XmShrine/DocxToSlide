import customtkinter as ctk
import re
import os
import subprocess
import threading
import sys
import shutil
from tkinter import filedialog, messagebox

# ==========================================
# 0. 全局设置
# ==========================================
ctk.set_appearance_mode("System")
ctk.set_default_color_theme("blue")

# 内置默认 Config (保底用)
DEFAULT_CONFIG_CONTENT = r"""\documentclass{article}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}
\usepackage{hyperref}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{pgfplots}
\pgfplotsset{compat=1.18}
\usepackage{ctex}
\usepackage[dvipsnames]{xcolor}
\usepackage{tikz}
\usepackage{tikz-3dplot}
\usetikzlibrary{calc}
\usepackage{bm}
\linespread{1.5}
\usepackage{geometry}
\geometry{left=2.54cm, right=2.54cm, top=3.18cm, bottom=3.18cm}
\allowdisplaybreaks
\setlength{\parindent}{2em}
"""

# ==========================================
# 1. 核心转换逻辑 (BeamerConverter - 1:1 Pixel Perfect)
# ==========================================
class BeamerConverter:
    def __init__(self, raw_input, options):
        self.raw_input = raw_input
        self.options = options
        self.SPLIT_MARKER = "%%%%SPLIT%%%%"
        
        self.env_stack = []
        self.result_frames = ""
        self.current_buffer = ""
        
        # 标题上下文 (带前缀)
        self.curr_sec_title = ""
        self.curr_sec_label = ""
        self.curr_sub_title = ""
        self.curr_sub_label = ""
        self.curr_subsub_title = ""
        self.curr_subsub_label = ""
        
        # 计数器
        self.sec_counter = 0
        self.sub_counter = 0
        self.sub_sub_counter = 0

    def _fix_floats(self, text, prevent_overflow):
        def replacer_figure(match):
            content = match.group(1)
            content = content.replace(r"\caption{", r"\captionof{figure}{")
            if prevent_overflow:
                content = re.sub(r"\\resizebox\{.*?\}(\s*)\{\s*!\s*\}", r"\\resizebox{!}{0.75\\textheight}", content)
                if "height=" not in content and "width=" not in content:
                    content = content.replace(r"\includegraphics", r"\includegraphics[height=0.75\textheight,keepaspectratio]")
                content = re.sub(r"height\s*=\s*[\d\.]+\\textwidth", "height=0.75\\textheight", content)
            return f"\\begin{{center}}\n{content}\n\\end{{center}}"

        def replacer_table(match):
            content = match.group(1)
            content = content.replace(r"\caption{", r"\captionof{table}{")
            return f"\\begin{{center}}\n{content}\n\\end{{center}}"

        text = re.sub(r"\\begin\{figure\}(?:\[.*?\])?([\s\S]*?)\\end\{figure\}", replacer_figure, text)
        text = re.sub(r"\\begin\{table\}(?:\[.*?\])?([\s\S]*?)\\end\{table\}", replacer_table, text)
        return text

    def _process_math_environments(self, text, max_rows):
        def replacer(match):
            star = match.group(1) or ""
            content = match.group(2)
            rows = [r.strip() for r in content.split(r'\\') if r.strip()]
            if len(rows) <= max_rows: return match.group(0)
            chunks = [rows[i:i + max_rows] for i in range(0, len(rows), max_rows)]
            result = ""
            for idx, chunk in enumerate(chunks):
                chunk_content = ' \\\\\n    '.join(chunk)
                result += f"\\begin{{align{star}}}\n    {chunk_content}\n\\end{{align{star}}}\n"
                if idx < len(chunks) - 1: result += "% [自动切割]\n"
            return result
        return re.sub(r"\\begin\{align(\*?)\}([\s\S]*?)\\end\{align\1\}", replacer, text)

    def _extract_info(self, line, type_name):
        # 正则优化：兼容 Pandoc 生成的紧凑或带空格的 label
        # 匹配: \section{标题}\label{xxx}
        pattern = fr"\\{type_name}\*?\{{(.*?)\}}(?:\s*\\label\{{(.*?)\}})?"
        match = re.search(pattern, line)
        title = match.group(1) if match else ""
        label = match.group(2) if match and match.group(2) else ""
        if label: label = f"\\label{{{label}}}"
        return title, label

    def _get_frame_header(self):
        title = ""
        label = ""
        subtitle = ""
        split_level = self.options['split_level']
        show_parent = self.options['show_parent_title']

        if split_level == 'section':
            title = self.curr_sec_title or "详细内容"
            label = self.curr_sec_label
        elif split_level == 'subsection':
            title = self.curr_sub_title or self.curr_sec_title or "详细内容"
            label = self.curr_sub_label or self.curr_sec_label
            if show_parent and self.curr_sec_title and self.curr_sub_title: 
                subtitle = f"§ {self.curr_sec_title}"
        else: # subsubsection
            if self.curr_subsub_title:
                title = self.curr_subsub_title
                label = self.curr_subsub_label
                if show_parent:
                    if self.curr_sub_title: subtitle = f"$\\hookrightarrow$ {self.curr_sub_title}"
                    elif self.curr_sec_title: subtitle = f"§ {self.curr_sec_title}"
            elif self.curr_sub_title:
                title = self.curr_sub_title
                label = self.curr_sub_label
                if show_parent and self.curr_sec_title: subtitle = f"§ {self.curr_sec_title}"
            elif self.curr_sec_title: 
                title = self.curr_sec_title
                label = self.curr_sec_label
            else: 
                title = "详细内容"

        # Frame Title 包含 Label 以支持跳转
        header = f"{{{title}}}{label}"
        if subtitle: header += f"\n\\framesubtitle{{{subtitle}}}"
        return header

    def _close_frame(self):
        if not self.current_buffer or not self.current_buffer.strip(): return
        
        closing_tags, opening_tags = "", ""
        temp_stack = list(self.env_stack)
        while temp_stack:
            env = temp_stack.pop()
            if env == "displaymath_bracket":
                closing_tags += "\n\\]"; opening_tags = "\\[\n" + opening_tags
            else:
                closing_tags += f"\n\\end{{{env}}}"; opening_tags = f"\\begin{{{env}}}\n" + opening_tags
        
        options_list = []
        if self.options['auto_break'] or "\\begin{longtable}" in self.current_buffer:
            options_list.append("allowframebreaks")
            
        frame_opts = f"[{','.join(options_list)}]" if options_list else ""
        self.result_frames += f"\\begin{{frame}}{frame_opts}{self._get_frame_header()}\n{self.current_buffer}{closing_tags}\n\\end{{frame}}\n\n"
        self.current_buffer = opening_tags

    def _should_split(self, line):
        if self.SPLIT_MARKER in line: return True
        is_sec = re.search(r"\\section\*?\{.*\}", line)
        is_sub = re.search(r"\\subsection\*?\{.*\}", line)
        is_subsub = re.search(r"\\subsubsection\*?\{.*\}", line)
        lvl = self.options['split_level']
        if lvl == 'section': return bool(is_sec)
        if lvl == 'subsection': return bool(is_sec or is_sub)
        return bool(is_sec or is_sub or is_subsub)

    def execute(self):
        input_preamble = ""
        body = self.raw_input
        if "\\begin{document}" in self.raw_input:
            parts = self.raw_input.split("\\begin{document}")
            input_preamble = parts[0]
            body = parts[1].split("\\end{document}")[0]

        # --- 生成导言区 ---
        doc_opts = []
        if self.options['font_size']: doc_opts.append(self.options['font_size'])
        if self.options['aspect_ratio'] and self.options['aspect_ratio'] != "43":
            doc_opts.append(f"aspectratio={self.options['aspect_ratio']}")
            
        new_preamble = f"\\documentclass[{','.join(doc_opts)}]{{beamer}}\n"
        new_preamble += r"""\usepackage{ctex}
\usepackage{amsmath,amssymb}
\usepackage{bm}
\usepackage{booktabs}
\usepackage{longtable}
\usepackage{tikz}
\usepackage{tikz-3dplot}
\usepackage{pgfplots}
\pgfplotsset{compat=newest}
\usepackage{caption} 
\usepackage{cleveref} 
\usepackage[export]{adjustbox} 

\allowdisplaybreaks[4]

% === 主题设置 ===
"""
        new_preamble += f"\\usetheme{{{self.options['theme']}}}\n"
        new_preamble += f"\\usecolortheme{{{self.options['color']}}}\n\n"
        
        new_preamble += r"\setbeamertemplate{itemize items}[circle]" + "\n"
        new_preamble += f"\\setcounter{{tocdepth}}{{{self.options['toc_depth']}}}\n"
        new_preamble += r"\setbeamertemplate{caption}[numbered]" + "\n"

        # [CRITICAL FIX] 修复编译报错：必须显式换行，否则Latex注释符%会吃掉后面的花括号
        if self.options['show_continuation']:
            new_preamble += r"""\setbeamertemplate{frametitle continuation}{%
    \ifnum\insertcontinuationcount>1
    \textmd{\small(\insertcontinuationcount)}
    \fi
}
"""
        else:
            new_preamble += r"\setbeamertemplate{frametitle continuation}{}" + "\n"

        if self.options['show_sec_num']:
            new_preamble += r"""\setbeamertemplate{section in toc}[sections numbered]
\setbeamertemplate{subsection in toc}[subsections numbered]
\setbeamertemplate{subsubsection in toc}[subsubsections numbered]
"""

        # [FIX] 确保 AtBeginSection 注入
        if self.options['section_page']:
            new_preamble += r"""
\AtBeginSection[]{
  \begin{frame}
  \vfill
  \centering
  \begin{beamercolorbox}[sep=8pt,center,shadow=true,rounded=true]{title}
    \usebeamerfont{title}\insertsectionhead\par%
  \end{beamercolorbox}
  \vfill
  \end{frame}
}
"""
        # Keep Def Logic (pro.html 白名单机制)
        if self.options['keep_def']:
            custom_defs = ""
            define_colors = re.findall(r"\\definecolor\{.*?\}\{.*?\}\{.*?\}", input_preamble)
            if define_colors: custom_defs += "\n% --- 自定义颜色 ---\n" + "\n".join(define_colors)
            
            tikz_libs = re.findall(r"\\usetikzlibrary\{.*?\}", input_preamble)
            if tikz_libs: custom_defs += "\n% --- TikZ 库 ---\n" + "\n".join(tikz_libs)
            
            pgf_sets = re.findall(r"\\pgfplotsset\{.*?\}", input_preamble)
            if pgf_sets: custom_defs += "\n" + "\n".join(pgf_sets)
            
            lines = input_preamble.split('\n')
            cmd_lines = []
            cmd_pattern = re.compile(r"^\\(newcommand|renewcommand|providecommand|def|DeclareMathOperator)")
            for line in lines:
                if cmd_pattern.match(line.strip()):
                    cmd_lines.append(line.strip())
            
            if cmd_lines: custom_defs += "\n% --- 自定义命令 ---\n" + "\n".join(cmd_lines)
            if custom_defs: new_preamble += custom_defs + "\n"

        # Metadata
        for tag in ["title", "author", "date", "subtitle", "institute"]:
            matches = re.findall(fr"\\{tag}(?:\[.*?\])?\{{.*?\}}", self.raw_input)
            if matches: new_preamble += matches[-1] + "\n"

        # Body Process
        if self.options['fix_float']:
            body = self._fix_floats(body, self.options['prevent_overflow'])
        if self.options['split_math']:
            body = self._process_math_environments(body, int(self.options['math_rows']))

        # [CRITICAL FIX] 强制检测 \maketitle，如果 Docx 没有生成，这里手动补上
        # 否则 目录 和 首页 都会丢失
        has_maketitle = "\\maketitle" in body
        if not has_maketitle:
            self.result_frames += "\\begin{frame}\n\\titlepage\n\\end{frame}\n\n"
            if self.options['need_toc']:
                self.result_frames += "\\begin{frame}[allowframebreaks]{目录}\n\\tableofcontents\n\\end{frame}\n\n"

        lines = body.split('\n')
        for line in lines:
            line = line.rstrip()
            if re.match(r"^\\(title|author|date|subtitle|institute)(?:\[.*\])?\{.*\}", line): continue
            
            # 如果原文里有 \maketitle，则使用原文的位置
            if "\\maketitle" in line:
                self._close_frame()
                self.result_frames += "\\begin{frame}\n\\titlepage\n\\end{frame}\n\n"
                if self.options['need_toc']:
                    self.result_frames += "\\begin{frame}[allowframebreaks]{目录}\n\\tableofcontents\n\\end{frame}\n\n"
                self.current_buffer = ""
                continue

            is_sec = re.search(r"\\section\*?\{([^}]+)\}", line)
            is_sub = re.search(r"\\subsection\*?\{([^}]+)\}", line)
            is_subsub = re.search(r"\\subsubsection\*?\{([^}]+)\}", line)
            
            if is_sec or is_sub or is_subsub:
                # [FIX] 恢复编号逻辑
                if self.options['show_sec_num'] and "*" not in line:
                    if is_sec: self.sec_counter += 1; self.sub_counter = 0; self.sub_sub_counter = 0
                    if is_sub: self.sub_counter += 1; self.sub_sub_counter = 0
                    if is_subsub: self.sub_sub_counter += 1
                
                # [FIX] 恢复前缀生成
                prefix = ""
                if self.options['show_sec_num'] and "*" not in line:
                    if is_sec: prefix = f"{self.sec_counter}. "
                    if is_sub: prefix = f"{self.sec_counter}.{self.sub_counter} "
                    if is_subsub: prefix = f"{self.sec_counter}.{self.sub_counter}.{self.sub_sub_counter} "

                if self._should_split(line):
                    self._close_frame()
                    # [CRITICAL] 必须写入原始 \section 以触发 TOC 和 AtBeginSection
                    if "*" not in line: self.result_frames += line + "\n"
                    
                    if is_sec: 
                        raw_t, raw_l = self._extract_info(line, "section")
                        self.curr_sec_title = prefix + raw_t; self.curr_sec_label = raw_l
                        self.curr_sub_title = ""; self.curr_sub_label = ""
                        self.curr_subsub_title = ""; self.curr_subsub_label = ""
                    if is_sub:
                        raw_t, raw_l = self._extract_info(line, "subsection")
                        self.curr_sub_title = prefix + raw_t; self.curr_sub_label = raw_l
                        self.curr_subsub_title = ""; self.curr_subsub_label = ""
                    if is_subsub:
                        raw_t, raw_l = self._extract_info(line, "subsubsection")
                        self.curr_subsub_title = prefix + raw_t; self.curr_subsub_label = raw_l
                    continue
                else:
                    raw_t, _ = self._extract_info(line, "section" if is_sec else "subsection" if is_sub else "subsubsection")
                    title_text = prefix + raw_t
                    # 更新上下文，即使不切分
                    if is_sec: self.curr_sec_title = title_text
                    if is_sub: self.curr_sub_title = title_text
                    if is_subsub: self.curr_subsub_title = title_text
                    
                    self.current_buffer += f"\\par\\bigskip\n\\textbf{{\\large {title_text}}}\n\\par\\medskip\n"
                    continue

            if self.SPLIT_MARKER in line:
                self._close_frame(); continue

            begin_match = re.search(r"\\begin\{([^}]+)\}", line)
            end_match = re.search(r"\\end\{([^}]+)\}", line)
            if begin_match and not end_match: self.env_stack.append(begin_match.group(1))
            elif end_match and not begin_match and self.env_stack: self.env_stack.pop()
            elif "\\[" in line and "\\]" not in line: self.env_stack.append("displaymath_bracket")
            elif "\\]" in line and "\\[" not in line and self.env_stack and self.env_stack[-1] == "displaymath_bracket": self.env_stack.pop()

            self.current_buffer += line + "\n"

        self._close_frame()
        return new_preamble + "\n\\begin{document}\n\n" + self.result_frames + "\n\n\\end{document}"


# ==========================================
# 2. 工作流引擎 (Workflow)
# ==========================================
class Workflow:
    @staticmethod
    def run(docx_path, config_path, options, log_callback):
        work_dir = os.path.dirname(docx_path)
        temp_config_created = False
        final_config_path = config_path

        try:
            if not final_config_path:
                auto_conf = os.path.join(work_dir, "config.tex")
                if os.path.exists(auto_conf):
                    final_config_path = auto_conf
                    log_callback("ℹ️ 自动检测到 config.tex")
                else:
                    log_callback("ℹ️ 使用内置默认 Config...")
                    final_config_path = os.path.join(work_dir, "temp_default_config.tex")
                    with open(final_config_path, "w", encoding="utf-8") as f:
                        f.write(DEFAULT_CONFIG_CONTENT)
                    temp_config_created = True

            step1_md = os.path.join(work_dir, "01_source.md")
            step2_body_tex = os.path.join(work_dir, "02_body_fragment.tex")
            step2_full_tex = os.path.join(work_dir, "02_article_full.tex")
            step3_beamer = os.path.join(work_dir, "03_beamer_final.tex")
            
            log_callback(f"Step 1: Docx -> Markdown")
            subprocess.run(['pandoc', docx_path, '-o', step1_md], check=True)

            log_callback(f"Step 2: Markdown -> LaTeX Body (无导言区)")
            subprocess.run(['pandoc', step1_md, '-o', step2_body_tex], check=True)

            log_callback(f"Step 3: 拼接 Config + Body")
            full_article_content = ""
            with open(final_config_path, 'r', encoding='utf-8') as f:
                full_article_content += f.read() + "\n"
            full_article_content += "\\begin{document}\n"
            if os.path.exists(step2_body_tex):
                with open(step2_body_tex, 'r', encoding='utf-8') as f:
                    full_article_content += f.read()
            full_article_content += "\n\\end{document}"

            with open(step2_full_tex, 'w', encoding='utf-8') as f:
                f.write(full_article_content)

            log_callback(f"Step 4: 执行核心转换算法")
            converter = BeamerConverter(full_article_content, options)
            final_tex_content = converter.execute()
            with open(step3_beamer, 'w', encoding='utf-8') as f:
                f.write(final_tex_content)

            log_callback(f"Step 5: 编译 PDF (XeLaTeX)")
            if not shutil.which("xelatex"):
                raise Exception("未找到 xelatex 命令，请安装 TinyTeX")
            
            cmd_compile = ['xelatex', '-interaction=nonstopmode', os.path.basename(step3_beamer)]
            
            subprocess.run(cmd_compile, cwd=work_dir, stdout=subprocess.PIPE, check=True)
            log_callback(f"  -> 第二次编译 (修正目录页码)...")
            subprocess.run(cmd_compile, cwd=work_dir, stdout=subprocess.PIPE, check=True)

            pdf_path = os.path.join(work_dir, "03_beamer_final.pdf")
            log_callback(f"✅ 成功! 输出文件:\n{pdf_path}")

        except subprocess.CalledProcessError as e:
            log_callback(f"❌ 外部命令错误: {e}")
        except Exception as e:
            log_callback(f"❌ 程序错误: {str(e)}")
            import traceback
            print(traceback.format_exc())
        finally:
            if temp_config_created and os.path.exists(final_config_path):
                try: os.remove(final_config_path)
                except: pass

# ==========================================
# 3. 汉化版 GUI 界面 (选项全回归)
# ==========================================
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Docx 转 Beamer 全能工具箱")
        self.geometry("950x780")
        
        self.docx_path = ""
        self.config_path = "" 

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # --- 顶部栏 ---
        self.frame_top = ctk.CTkFrame(self, fg_color="transparent")
        self.frame_top.grid(row=0, column=0, padx=20, pady=(15, 5), sticky="ew")
        
        self.lbl_title = ctk.CTkLabel(self.frame_top, text="Docx 转 Beamer 智能工具", font=("Microsoft YaHei", 20, "bold"))
        self.lbl_title.pack(side="left")
        
        self.btn_help = ctk.CTkButton(self.frame_top, text="安装环境依赖", width=100, fg_color="#607D8B", command=self.show_install_help)
        self.btn_help.pack(side="right")

        # --- 主内容区 ---
        self.frame_main = ctk.CTkFrame(self)
        self.frame_main.grid(row=1, column=0, padx=20, pady=10, sticky="ew")

        # 1. 文件选择
        self.btn_docx = ctk.CTkButton(self.frame_main, text="选择 Word 文档 (.docx)", command=self.sel_docx, width=180)
        self.btn_docx.grid(row=0, column=0, padx=15, pady=15)
        self.lbl_docx = ctk.CTkLabel(self.frame_main, text="未选择文件", text_color="gray", anchor="w")
        self.lbl_docx.grid(row=0, column=1, sticky="w", padx=5)

        self.btn_conf = ctk.CTkButton(self.frame_main, text="选择 Config (可选)", command=self.sel_conf, width=180, fg_color="transparent", border_width=2, text_color=("gray10", "#DCE4EE"))
        self.btn_conf.grid(row=1, column=0, padx=15, pady=(0,15))
        self.lbl_conf = ctk.CTkLabel(self.frame_main, text="默认: 使用内置标准配置", text_color="gray", anchor="w")
        self.lbl_conf.grid(row=1, column=1, sticky="w", padx=5)

        # 分割线
        ctk.CTkFrame(self.frame_main, height=2, fg_color="gray80").grid(row=2, column=0, columnspan=2, sticky="ew", padx=15, pady=5)

        # 2. 详细选项 (还原 Pro.html 所有选项)
        self.frame_opts = ctk.CTkFrame(self.frame_main, fg_color="transparent")
        self.frame_opts.grid(row=3, column=0, columnspan=2, padx=15, pady=10, sticky="ew")

        # 第一列: 文档结构
        self.add_section_label(self.frame_opts, "文档结构", 0, 0)
        self.opt_split = ctk.CTkOptionMenu(self.frame_opts, values=["subsubsection", "subsection", "section"])
        self.opt_split.set("subsubsection")
        self.opt_split.grid(row=1, column=0, padx=5, pady=2, sticky="ew")
        
        self.chk_toc = ctk.CTkCheckBox(self.frame_opts, text="生成目录页")
        self.chk_toc.select()
        self.chk_toc.grid(row=2, column=0, sticky="w", padx=5, pady=2)
        
        self.opt_toc_depth = ctk.CTkOptionMenu(self.frame_opts, values=["1", "2", "3"], width=100)
        self.opt_toc_depth.set("3")
        self.opt_toc_depth.grid(row=3, column=0, padx=5, pady=2, sticky="w")
        
        self.chk_sec_page = ctk.CTkCheckBox(self.frame_opts, text="章节独立封面")
        self.chk_sec_page.select()
        self.chk_sec_page.grid(row=4, column=0, sticky="w", padx=5, pady=2)
        
        self.chk_sec_num = ctk.CTkCheckBox(self.frame_opts, text="显示章节编号(1.1)")
        self.chk_sec_num.select()
        self.chk_sec_num.grid(row=5, column=0, sticky="w", padx=5, pady=2)

        # 第二列: 自动分页与间距
        self.add_section_label(self.frame_opts, "自动分页", 0, 1)
        self.chk_auto_break = ctk.CTkCheckBox(self.frame_opts, text="自动跨页延伸")
        self.chk_auto_break.select()
        self.chk_auto_break.grid(row=1, column=1, sticky="w", padx=5, pady=2)
        
        self.chk_cont = ctk.CTkCheckBox(self.frame_opts, text="显示分页编号 (1)")
        self.chk_cont.select()
        self.chk_cont.grid(row=2, column=1, sticky="w", padx=5, pady=2)
        
        self.chk_parent = ctk.CTkCheckBox(self.frame_opts, text="显示父级标题")
        self.chk_parent.select()
        self.chk_parent.grid(row=3, column=1, sticky="w", padx=5, pady=2)

        # 第三列: 智能修复
        self.add_section_label(self.frame_opts, "智能修复", 0, 2)
        self.chk_fix_float = ctk.CTkCheckBox(self.frame_opts, text="图片去浮动")
        self.chk_fix_float.select()
        self.chk_fix_float.grid(row=1, column=2, sticky="w", padx=5, pady=2)
        
        self.chk_overflow = ctk.CTkCheckBox(self.frame_opts, text="防止图片溢出", text_color="red")
        self.chk_overflow.select()
        self.chk_overflow.grid(row=2, column=2, sticky="w", padx=5, pady=2)
        
        self.chk_keep_def = ctk.CTkCheckBox(self.frame_opts, text="保留自定义宏")
        self.chk_keep_def.select()
        self.chk_keep_def.grid(row=3, column=2, sticky="w", padx=5, pady=2)

        # 第四列: 主题与外观
        self.add_section_label(self.frame_opts, "主题与外观", 0, 3)
        self.opt_theme = ctk.CTkOptionMenu(self.frame_opts, values=["Madrid", "Warsaw", "CambridgeUS", "Antibes", "Berkeley", "default"])
        self.opt_theme.set("Madrid")
        self.opt_theme.grid(row=1, column=3, padx=5, pady=2, sticky="ew")
        
        self.opt_color = ctk.CTkOptionMenu(self.frame_opts, values=["default", "beaver", "dolphin", "wolverine", "albatross"])
        self.opt_color.set("default")
        self.opt_color.grid(row=2, column=3, padx=5, pady=2, sticky="ew")
        
        self.opt_font = ctk.CTkOptionMenu(self.frame_opts, values=["10pt", "11pt", "12pt", "14pt"], width=80)
        self.opt_font.set("11pt")
        self.opt_font.grid(row=3, column=3, padx=5, pady=2, sticky="w")
        
        self.opt_aspect = ctk.CTkOptionMenu(self.frame_opts, values=["43", "169", "1610"], width=80)
        self.opt_aspect.set("169")
        self.opt_aspect.grid(row=4, column=3, padx=5, pady=2, sticky="w")

        self.chk_math = ctk.CTkCheckBox(self.frame_opts, text="长公式自动切割")
        self.chk_math.select()
        self.chk_math.grid(row=5, column=3, sticky="w", padx=5, pady=2)
        
        self.entry_math = ctk.CTkEntry(self.frame_opts, width=50, placeholder_text="8")
        self.entry_math.insert(0, "8")
        self.entry_math.grid(row=6, column=3, sticky="w", padx=35)


        # --- 运行按钮 ---
        self.btn_run = ctk.CTkButton(self, text="开始全流程转换", command=self.start, height=50, font=("Microsoft YaHei", 16, "bold"), fg_color="#2E7D32", hover_color="#1B5E20")
        self.btn_run.grid(row=2, column=0, padx=20, pady=(10, 20), sticky="ew")

        # --- 日志框 ---
        self.log_box = ctk.CTkTextbox(self, font=("Consolas", 12), fg_color="#1e1e1e", text_color="#dcdcdc")
        self.log_box.grid(row=3, column=0, padx=20, pady=(0, 20), sticky="nsew")

    def add_section_label(self, parent, text, r, c):
        ctk.CTkLabel(parent, text=text, font=("Microsoft YaHei", 12, "bold"), text_color="gray").grid(row=r, column=c, sticky="w", padx=5, pady=(0, 5))

    def sel_docx(self):
        p = filedialog.askopenfilename(filetypes=[("Word Document", "*.docx")])
        if p:
            self.docx_path = p
            self.lbl_docx.configure(text=os.path.basename(p), text_color=("#333", "white"))
            ac = os.path.join(os.path.dirname(p), "config.tex")
            if os.path.exists(ac):
                self.config_path = ac
                self.lbl_conf.configure(text=f"自动检测: {os.path.basename(ac)}", text_color="#2E7D32")

    def sel_conf(self):
        p = filedialog.askopenfilename(filetypes=[("TeX Config", "*.tex")])
        if p:
            self.config_path = p
            self.lbl_conf.configure(text=os.path.basename(p), text_color=("#333", "white"))

    def show_install_help(self):
        msg = """【环境安装指南】

[MacOS 用户]
1. 打开终端 (Terminal)
2. 安装 Pandoc: brew install pandoc
3. 安装 TinyTeX: curl -L https://yihui.org/tinytex/install-unx.sh | sh
4. 安装宏包: tlmgr install ctex beamer pgf plots caption cleveref adjustbox geometry booktabs

[Windows 用户]
1. 下载安装 Pandoc (https://pandoc.org/installing.html)
2. 打开 PowerShell (管理员)，运行:
   iwr -useb yihui.org/tinytex/install-bin-windows.bat | iex
3. 安装宏包:
   tlmgr install ctex beamer pgf plots caption cleveref adjustbox geometry booktabs
"""
        messagebox.showinfo("安装指南", msg)

    def log(self, msg):
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def start(self):
        if not self.docx_path:
            messagebox.showwarning("提示", "请先选择一个 Word 文档！")
            return
        self.btn_run.configure(state="disabled", text="正在处理中...")
        self.log_box.delete("1.0", "end")
        
        opts = {
            'split_level': self.opt_split.get(),
            'need_toc': self.chk_toc.get(),
            'toc_depth': int(self.opt_toc_depth.get()),
            'section_page': self.chk_sec_page.get(),
            'show_sec_num': self.chk_sec_num.get(),
            'auto_break': self.chk_auto_break.get(),
            'show_continuation': self.chk_cont.get(),
            'show_parent_title': self.chk_parent.get(),
            'fix_float': self.chk_fix_float.get(),
            'prevent_overflow': self.chk_overflow.get(),
            'keep_def': self.chk_keep_def.get(),
            'theme': self.opt_theme.get(),
            'color': self.opt_color.get(),
            'aspect_ratio': self.opt_aspect.get(),
            'font_size': self.opt_font.get(),
            'split_math': self.chk_math.get(),
            'math_rows': self.entry_math.get()
        }
        
        threading.Thread(target=lambda: self.run_wf(opts)).start()

    def run_wf(self, opts):
        Workflow.run(self.docx_path, self.config_path, opts, self.log)
        self.btn_run.configure(state="normal", text="开始全流程转换")

if __name__ == "__main__":
    app = App()
    app.mainloop()