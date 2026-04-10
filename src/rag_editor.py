import os
import sys
import logging
import customtkinter as ctk
from typing import Optional
from tkinter import filedialog, messagebox
from py_llm_api.LLMS import EMBED_MODELS
from py_llm_api.RAG_LanceDB import RAG_LanceDB
from py_libraries.CUiOp import CheckableFileList
from py_libraries.LanguageOp import LanguageTranslator, get_current_input_language
from py_libraries.StringOp import is_string_valid
import typing
from pathlib import Path

# 配置日誌
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("RAG_Editor")

# === 常數 ===
DEFAULT_EMBED_DIR = "./embed_models"


# 獲取資源路徑
def get_resource_path(relative_path: str) -> str:
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, relative_path)


# 從 Literal 取出所有模型名稱字串
EMBED_MODEL_OPTIONS: list[str] = list(typing.get_args(EMBED_MODELS))


class CollectionManagerDialog(ctk.CTkToplevel):
    """Collection 新增 / 刪除管理對話框"""

    def __init__(self, parent: "RAG_LanceDB_Editor"):
        super().__init__(parent)
        self.parent_app = parent
        self.title(self._t("collection_manager_title", "Collection Manager"))
        self.geometry("400x500")
        self.resizable(False, False)
        self.grab_set()  # 強制 modal

        # ── 新增 Collection 區 ──────────────────────────
        add_frame = ctk.CTkFrame(self)
        add_frame.pack(fill="x", padx=16, pady=(16, 8))

        ctk.CTkLabel(
            add_frame,
            text=self._t("collection_add_label", "Add Collection:"),
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", padx=8, pady=(8, 4))

        entry_row = ctk.CTkFrame(add_frame, fg_color="transparent")
        entry_row.pack(fill="x", padx=8, pady=(0, 8))
        entry_row.grid_columnconfigure(0, weight=1)

        self.entry_new = ctk.CTkEntry(
            entry_row,
            placeholder_text=self._t("collection_name_placeholder", "Enter new Collection name"),
        )
        self.entry_new.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.entry_new.bind("<Return>", lambda e: self._add_collection())

        ctk.CTkButton(
            entry_row,
            text=self._t("add", "Add"),
            width=60,
            command=self._add_collection,
        ).grid(row=0, column=1)

        # ── 現有 Collections 清單 ─────────────────────────
        ctk.CTkLabel(
            self,
            text=self._t("collection_existing_label", "Existing Collections:"),
            font=("Arial", 12, "bold"),
        ).pack(anchor="w", padx=16, pady=(8, 4))

        self.collection_list = CheckableFileList(self)
        self.collection_list.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        # ── 底部按鈕 ──────────────────────────────────────
        btn_row = ctk.CTkFrame(self, fg_color="transparent")
        btn_row.pack(fill="x", padx=16, pady=(0, 16))
        btn_row.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            btn_row,
            text=self._t("delete_selected", "Delete Selected"),
            fg_color="#c0392b",
            hover_color="#922b21",
            command=self._delete_selected,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")

        ctk.CTkButton(
            btn_row,
            text=self._t("close", "Close"),
            command=self.destroy,
        ).grid(row=0, column=1, padx=(4, 0), sticky="ew")

        self._refresh_list()

    def _t(self, key: str, default: str = "") -> str:
        return self.parent_app._t(key, default)

    def _refresh_list(self):
        rag = self.parent_app.rag_engine
        names = list(rag.get_list_collection_name()) if rag else []
        self.collection_list.set_files(names)

    def _add_collection(self):
        name = self.entry_new.get().strip()
        if not name:
            return
        rag = self.parent_app.rag_engine
        if not rag:
            return
        # 設定為目前 collection（資料表將在新增檔案時建立）
        rag.set_collection_name(name)
        self.entry_new.delete(0, "end")
        self._refresh_list()
        self.parent_app.sync_collection_combo()

    def _delete_selected(self):
        selected = self.collection_list.get_selected()
        if not selected:
            messagebox.showwarning(
                self._t("not_selected", "Not Selected"),
                self._t("select_collection_first", "Please check collections to delete first"),
                parent=self,
            )
            return
        names = "\n".join(f"• {n}" for n in selected)
        confirm_msg = (
            self._t("collection_delete_confirm",
                    "Are you sure to delete the following {count} collection(s) and all their data?")
            .format(count=len(selected))
            + f"\n\n{names}"
        )
        if not messagebox.askyesno(
            self._t("confirm_delete", "Confirm Delete"),
            confirm_msg,
            parent=self,
        ):
            return
        rag = self.parent_app.rag_engine
        for name in selected:
            rag.delete_collection(name)
        self._refresh_list()
        self.parent_app.sync_collection_combo()


class RAG_LanceDB_Editor(ctk.CTk):
    def __init__(self):
        super().__init__()

        # 初始化多語言
        languages_path = get_resource_path("languages.xlsx")
        if os.path.exists(languages_path):
            self.translator = LanguageTranslator(languages_path)
            sys_lang = get_current_input_language()
            sys_lang_name = sys_lang.get("language_name")
            if sys_lang_name in self.translator.get_languages():
                self.my_language = sys_lang_name
            else:
                self.my_language = self.translator.get_languages()[0]
            self.translator.set_current_language(self.my_language)
        else:
            self.translator = None
            logger.warning(f"Language file not found: {languages_path}")

        self.rag_engine: Optional[RAG_LanceDB] = None

        self.title(self._t("app_title", "Local RAG Knowledge Base Manager"))
        self.geometry("900x600")
        ctk.set_appearance_mode("dark")

        # 鍵盤快捷鍵
        self.bind("<Control-q>", lambda e: self.quit())
        self.bind("<Control-q>", lambda e: self.on_closing())

        # 配置全域 Row：上區自動高度，下區填滿剩餘空間
        self.grid_rowconfigure(0, weight=0)  # 上區
        self.grid_rowconfigure(1, weight=1)  # 下區
        self.grid_columnconfigure(0, weight=1)

        # --- 1. 上區：資料庫路徑配置 (橫跨全寬) ---
        self.top_section = ctk.CTkFrame(self, height=60, corner_radius=0)
        self.top_section.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 5))
        self.top_section.grid_columnconfigure(1, weight=0)
        self.top_section.grid_columnconfigure(2, weight=1)
        LABEL_W = 110  # 左側標籤固定寬度

        # 列 0：資料庫路徑
        ctk.CTkLabel(
            self.top_section,
            text=self._t("db_path_label", "Database Path:"),
            font=("Arial", 12, "bold"),
            width=LABEL_W,
            anchor="e",
        ).grid(row=0, column=0, padx=(10, 6), pady=(8, 3), sticky="e")

        row0_frame = ctk.CTkFrame(self.top_section, fg_color="transparent")
        row0_frame.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, 10), pady=(8, 3))
        row0_frame.grid_columnconfigure(1, weight=1)

        self.btn_db = ctk.CTkButton(
            row0_frame,
            text=self._t("select_folder", "Select Folder"),
            width=100,
            height=28,
            command=self.select_persist_directory,
        )
        self.btn_db.grid(row=0, column=0, padx=(0, 8))

        self.lbl_db = ctk.CTkLabel(
            row0_frame,
            text=self._t("no_path_selected", "No path selected"),
            font=("Arial", 11),
            text_color="#aaa",
            anchor="w",
        )
        self.lbl_db.grid(row=0, column=1, sticky="ew")

        # 列 1：Embed 模型目錄
        ctk.CTkLabel(
            self.top_section,
            text=self._t("embed_model_dir_label", "Model Directory:"),
            font=("Arial", 12, "bold"),
            width=LABEL_W,
            anchor="e",
        ).grid(row=1, column=0, padx=(10, 6), pady=3, sticky="e")

        row1_frame = ctk.CTkFrame(self.top_section, fg_color="transparent")
        row1_frame.grid(row=1, column=1, columnspan=2, sticky="ew", padx=(0, 10), pady=3)
        row1_frame.grid_columnconfigure(1, weight=1)

        self.btn_embed_dir = ctk.CTkButton(
            row1_frame,
            text=self._t("select_folder", "Select Folder"),
            width=100,
            height=28,
            command=self.select_embed_model_dir,
        )
        self.btn_embed_dir.grid(row=0, column=0, padx=(0, 8))

        self.lbl_embed_dir = ctk.CTkLabel(
            row1_frame,
            text="./embed_models",
            font=("Arial", 11),
            text_color="#aaa",
            anchor="w",
        )
        self.lbl_embed_dir.grid(row=0, column=1, sticky="ew")

        # 列 2：Embedding 模型名稱
        ctk.CTkLabel(
            self.top_section,
            text=self._t("embed_model_label", "Embedding Model:"),
            font=("Arial", 12, "bold"),
            width=LABEL_W,
            anchor="e",
        ).grid(row=2, column=0, padx=(10, 6), pady=3, sticky="e")

        self.combo_embed_model = ctk.CTkComboBox(
            self.top_section,
            values=EMBED_MODEL_OPTIONS,
            width=400,
            height=28,
            font=("Arial", 11),
            command=self.on_embed_model_changed,
        )
        self.combo_embed_model.set("sentence-transformers/all-MiniLM-L6-v2")
        self.combo_embed_model.grid(
            row=2, column=1, columnspan=2, padx=(0, 10), pady=3, sticky="w"
        )

        # 列 3：Collection 名稱 (資料表名稱)
        ctk.CTkLabel(
            self.top_section,
            text=self._t("collection_label", "Collection:"),
            font=("Arial", 12, "bold"),
            width=LABEL_W,
            anchor="e",
        ).grid(row=3, column=0, padx=(10, 6), pady=(3, 8), sticky="e")

        self.combo_collection = ctk.CTkComboBox(
            self.top_section,
            values=["documents"],
            width=340,
            height=28,
            font=("Arial", 11),
            command=self.on_collection_changed,
        )
        self.combo_collection.set("documents")
        self.combo_collection.grid(
            row=3, column=1, padx=(0, 8), pady=(3, 8), sticky="w"
        )
        # 允許使用者輸入新 collection 名稱後按 Enter 套用
        self.combo_collection._entry.bind(
            "<Return>", lambda e: self.on_collection_changed(self.combo_collection.get())
        )

        ctk.CTkButton(
            self.top_section,
            text=self._t("manage", "Manage"),
            width=60,
            height=28,
            command=self.open_collection_manager,
        ).grid(row=3, column=2, padx=(0, 10), pady=(3, 8), sticky="w")

        # --- 2. 下區：主體內容區域 (包含左側選單與右側主介面) ---
        self.content_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.content_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(5, 10))

        self.content_frame.grid_columnconfigure(0, weight=0)  # 左選單
        self.content_frame.grid_columnconfigure(1, weight=1)  # 右主介面
        self.content_frame.grid_rowconfigure(0, weight=1)

        # --- 2a. 左側選單：檔案管理 ---
        self.sidebar = ctk.CTkFrame(self.content_frame, width=250)
        self.sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(2, weight=1)
        self.sidebar.grid_columnconfigure(0, weight=1)

        btn_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        btn_frame.grid(row=0, column=0, sticky="ew", padx=10, pady=(12, 4))
        btn_frame.grid_columnconfigure((0, 1), weight=1)

        self.btn_add = ctk.CTkButton(
            btn_frame,
            text=self._t("add_file", "Add File"),
            fg_color="green",
            command=self.add_files,
        )
        self.btn_add.grid(row=0, column=0, padx=(0, 4), sticky="ew")

        self.btn_del = ctk.CTkButton(
            btn_frame,
            text=self._t("delete_selected", "Delete Selected"),
            fg_color="#c0392b",
            hover_color="#922b21",
            command=self.delete_selected_files,
        )
        self.btn_del.grid(row=0, column=1, padx=(4, 0), sticky="ew")

        ctk.CTkLabel(
            self.sidebar,
            text=self._t("file_list_label", "Imported File List:"),
            font=("Arial", 12, "bold"),
        ).grid(row=1, column=0, sticky="w", padx=12, pady=(4, 2))

        # ★ 可多選清單元件
        self.file_list_widget = CheckableFileList(self.sidebar)
        self.file_list_widget.grid(row=2, column=0, sticky="nsew", padx=8, pady=(0, 10))

        # --- 2b. 右側主介面：查詢與顯示 ---
        self.main_frame = ctk.CTkFrame(self.content_frame)
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        self.query_entry = ctk.CTkEntry(
            self.main_frame,
            placeholder_text=self._t("query_placeholder", "Enter question to search..."),
            height=40,
        )
        self.query_entry.pack(fill="x", padx=20, pady=20)
        self.query_entry.bind("<Return>", lambda e: self.run_query())

        self.result_box = ctk.CTkTextbox(self.main_frame, font=("Arial", 14))
        self.result_box.pack(fill="both", expand=True, padx=20, pady=10)

    # ── 事件處理 ──────────────────────────────────────────────
    def _t(self, key: str, default: str = "") -> str:
        """翻譯 helper"""
        if self.translator:
            return self.translator.translate(key)
        return default

    def select_embed_model_dir(self):
        path = filedialog.askdirectory(
            title=self._t("select_embed_model_dir_title", "Select Embedding Model Directory")
        )
        if path:
            self.lbl_embed_dir.configure(text=path)
            if self.rag_engine:
                self.rag_engine.set_embed_model_dir(path)

    def on_embed_model_changed(self, model_name: str):
        if self.rag_engine:
            self.rag_engine.set_embed_model_name(model_name)

    def on_collection_changed(self, collection_name: str):
        if not collection_name:
            return
        if self.rag_engine:
            self.rag_engine.set_collection_name(collection_name)
            self.refresh_file_list()

    def open_collection_manager(self):
        if not self.rag_engine or self.rag_engine.persist_directory is None:
            return messagebox.showwarning(
                self._t("warning", "Warning"),
                self._t("select_db_first", "Please select database path first"),
            )
        CollectionManagerDialog(self)

    def sync_collection_combo(self):
        """對話框變更後，將 combo 清單與選中值同步回主視窗"""
        if not self.rag_engine:
            return
        actual_table = self.rag_engine.table_name
        existing = list(self.rag_engine.get_list_collection_name() or [])
        if actual_table not in existing:
            existing = [actual_table] + existing
        self.combo_collection.configure(values=existing)
        self.combo_collection.set(actual_table)
        self.refresh_file_list()

    def select_persist_directory(self):
        path = filedialog.askdirectory()
        if not path:
            return

        embed_dir = self.lbl_embed_dir.cget("text")
        embed_model = self.combo_embed_model.get()

        if self.rag_engine:
            self.rag_engine.connect(path)  # connect 內部已讀取 meta 並覆蓋 model_name
        else:
            self.rag_engine = RAG_LanceDB(
                persist_directory=path,
                embed_model_dir=embed_dir,
                embed_model_name=embed_model,
            )

        self.lbl_db.configure(text=path)

        # connect 後 rag_engine 的值已是 meta 的正確值，直接同步到 UI
        actual_model = self.rag_engine.embed_model_name
        actual_dir = self.rag_engine.embed_model_dir
        has_meta = bool(self.rag_engine._load_meta())
        has_data = bool(self.rag_engine.get_list_filename())

        if not has_meta and has_data:
            messagebox.showwarning(
                self._t("cannot_confirm_model", "Cannot confirm model"),
                self._t("old_db_warning", "This database has no model record (old version).")
                + f"\n\n{actual_model}\n"
                + self._t("old_db_warning", ""),
            )
        elif actual_model and actual_model != embed_model:
            self.combo_embed_model.set(actual_model)
            messagebox.showinfo(
                self._t("model_auto_switched", "Model Auto-switched"),
                self._t("db_created_with_model", "This database was created with model")
                + f" 「{actual_model}」",
            )
        if actual_model:
            self.combo_embed_model.set(actual_model)

        if actual_dir:
            self.lbl_embed_dir.configure(text=actual_dir)

        # 同步 collection 下拉選單
        actual_table = self.rag_engine.table_name
        existing_collections = list(self.rag_engine.get_list_collection_name() or [])
        if actual_table not in existing_collections:
            existing_collections = [actual_table] + existing_collections
        self.combo_collection.configure(values=existing_collections)
        self.combo_collection.set(actual_table)

        self.refresh_file_list()

    def on_closing(self):
        """關閉應用程式時清理資源"""
        logger.info("正在關閉應用程式...")
        if self.rag_engine:
            pass
        self.destroy()

    def refresh_file_list(self):
        if not self.rag_engine or self.rag_engine.persist_directory is None:
            return
        files = self.rag_engine.get_list_filename()
        self.file_list_widget.set_files(files or [])
        self.result_box.delete("1.0", "end")
        if not files:
            self.result_box.insert(
                "end", self._t("no_files", "No files in database. Click Add File to import.")
            )

    def add_files(self):
        if not self.rag_engine or self.rag_engine.persist_directory is None:
            return messagebox.showwarning(
                self._t("warning", "Warning"),
                self._t("select_db_first", "Please select database path first"),
            )

        paths = filedialog.askopenfilenames(
            filetypes=[
                ("Documents", "*.pdf *.docx *.doc *.pptx *.ppt *.txt *.md *.xlsx *.xls")
            ]
        )
        if paths:
            try:
                self.rag_engine.add_files(paths)
                self.refresh_file_list()
                messagebox.showinfo(
                    self._t("success", "Success"),
                    self._t("files_indexed", "Files indexed successfully!"),
                )
            except Exception as e:
                logger.error(f"Failed to add files: {e}")
                messagebox.showerror(
                    self._t("error", "Error"),
                    f"{self._t('add_files_failed', 'Failed to add files')}: {str(e)}",
                )

    def delete_selected_files(self):
        selected = self.file_list_widget.get_selected()
        if not selected:
            return messagebox.showwarning(
                self._t("not_selected", "Not Selected"),
                self._t("select_files_first", "Please check files to delete first"),
            )
        names = "\n".join(f"• {f}" for f in selected)
        confirm_msg = (
            self._t("delete_files_confirm",
                    "Are you sure to delete the following {count} file(s) and their vector data?")
            .format(count=len(selected))
            + f"\n\n{names}"
        )
        if messagebox.askyesno(self._t("confirm_delete", "Confirm Delete"), confirm_msg):
            for file_name in selected:
                self.rag_engine.delete_file(file_name)
            self.refresh_file_list()

    def run_query(self):
        q = self.query_entry.get()
        if not q:
            return
        self.result_box.delete("1.0", "end")
        self.result_box.insert(
            "end", self._t("searching", "Searching...") + "\n" + "-" * 30 + "\n"
        )

        try:
            results = self.rag_engine.query(q)
            self.result_box.delete("1.0", "end")
            for i, res in enumerate(results):
                self.result_box.insert("end", f"[{i + 1}]\n{res}\n\n")
            if not results:
                self.result_box.insert(
                    "end", self._t("no_results", "No relevant results found")
                )

        except ValueError as e:
            self.result_box.delete("1.0", "end")
            self.result_box.insert(
                "end", f"⚠️ {self._t('query_error', 'Query Error')}\n\n{e}"
            )

        except FileNotFoundError as e:
            self.result_box.delete("1.0", "end")
            self.result_box.insert(
                "end", f"⚠️ {self._t('model_not_found', 'Model Not Found')}\n\n{e}"
            )

        except Exception as e:
            self.result_box.delete("1.0", "end")
            self.result_box.insert(
                "end",
                f"❌ {self._t('unexpected_error', 'Unexpected Error')}\n\n{type(e).__name__}: {e}",
            )


if __name__ == "__main__":
    app = RAG_LanceDB_Editor()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()