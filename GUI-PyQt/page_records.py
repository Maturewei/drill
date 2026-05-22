# page_records.py
import os
import json
from datetime import datetime
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QTableWidget, QTableWidgetItem,
                             QHeaderView, QLineEdit, QMessageBox)
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont

# 本地数据持久化文件
RECORDS_FILE = "detection_records.json"


class RecordsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.records_data = []
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        # 1. 顶部标题和操作栏
        header_layout = QHBoxLayout()
        title = QLabel("📄 历史检测记录中心")
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #333333;")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("暂未开放搜索，未来可拓展...")
        self.search_input.setFixedWidth(250)
        self.search_input.setEnabled(False)
        self.search_input.setStyleSheet(
            "padding: 8px; border: 1px solid #D0D0D0; border-radius: 4px; background: #F1F3F4;")

        btn_refresh = QPushButton("刷新记录")
        btn_refresh.setStyleSheet("""
            QPushButton { background-color: #FFFFFF; border: 1px solid #D0D0D0; border-radius: 4px; padding: 8px 15px; }
            QPushButton:hover { background-color: #E9ECEF; }
        """)
        btn_refresh.clicked.connect(self.load_local_data)

        header_layout.addWidget(title)
        header_layout.addStretch()
        header_layout.addWidget(self.search_input)
        header_layout.addWidget(btn_refresh)
        layout.addLayout(header_layout)

        # 2. 数据表格
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["序号", "视频源名称", "检测完成时间", "进退钻总数", "平均FPS", "报表状态", "操作"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Fixed)
        self.table.setColumnWidth(6, 100)

        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("""
            QTableWidget { background-color: #FFFFFF; border: 1px solid #D0D0D0; border-radius: 4px; alternate-background-color: #F8F9FA;}
            QHeaderView::section { background-color: #F1F3F4; border: none; border-bottom: 1px solid #D0D0D0; padding: 12px; font-weight: bold; color: #333;}
        """)
        layout.addWidget(self.table)

        # 启动时自动加载本地持久化数据
        self.load_local_data()

    def load_local_data(self):
        """从本地 JSON 文件加载记录"""
        self.table.setRowCount(0)
        if os.path.exists(RECORDS_FILE):
            try:
                with open(RECORDS_FILE, 'r', encoding='utf-8') as f:
                    self.records_data = json.load(f)
            except Exception as e:
                self.records_data = []
        else:
            self.records_data = []

        # 逆序渲染，让最新的记录在最上面
        for index, rec in enumerate(reversed(self.records_data)):
            self._insert_row(index, rec, len(self.records_data) - 1 - index)

    def _insert_row(self, row_idx, rec, real_index):
        """渲染单行数据"""
        self.table.insertRow(row_idx)
        self.table.setItem(row_idx, 0, QTableWidgetItem(str(row_idx + 1)))
        self.table.setItem(row_idx, 1, QTableWidgetItem(str(rec.get("name", "Unknown"))))
        self.table.setItem(row_idx, 2, QTableWidgetItem(str(rec.get("date", ""))))

        count_item = QTableWidgetItem(str(rec.get("count", 0)))
        count_item.setForeground(Qt.darkGreen)
        count_item.setFont(QFont("Arial", 10, QFont.Bold))
        self.table.setItem(row_idx, 3, count_item)

        self.table.setItem(row_idx, 4, QTableWidgetItem(f"{rec.get('fps', 0.0):.1f}"))
        self.table.setItem(row_idx, 5, QTableWidgetItem(str(rec.get("status", "已完成"))))

        # 动态插入专属删除按钮
        btn_delete = QPushButton("🗑️ 删除")
        btn_delete.setStyleSheet("""
            QPushButton { color: #DC3545; background: transparent; border: 1px solid #DC3545; border-radius: 4px; padding: 4px; font-weight: bold;}
            QPushButton:hover { background-color: #DC3545; color: white; }
        """)
        # 绑定点击事件，将该数据在 self.records_data 中的真实索引传入
        btn_delete.clicked.connect(lambda _, r_idx=real_index: self._delete_record(r_idx))
        self.table.setCellWidget(row_idx, 6, btn_delete)

    def add_record(self, name, date, count, fps, status):
        """核心推演完成时调用：新增一条记录并保存到本地 JSON"""
        new_record = {
            "name": name,
            "date": date,
            "count": count,
            "fps": fps,
            "status": status
        }
        self.records_data.append(new_record)

        # 写入文件
        try:
            with open(RECORDS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.records_data, f, ensure_ascii=False, indent=4)
        except Exception as e:
            print(f"记录保存失败: {e}")

        # 重新加载UI
        self.load_local_data()

    def _delete_record(self, real_index):
        """彻底删除某条记录"""
        reply = QMessageBox.question(
            self, '确认删除', '确定要彻底删除这条历史检测记录吗？(不可恢复)',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            if 0 <= real_index < len(self.records_data):
                del self.records_data[real_index]
                # 更新本地文件
                with open(RECORDS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(self.records_data, f, ensure_ascii=False, indent=4)
                # 重新刷新表格
                self.load_local_data()