# main_dashboard.py
import sys
import time
import os
import math
import cv2
import warnings
import numpy as np
from datetime import datetime
from pathlib import Path
from loguru import logger

# === 屏蔽 Python 层的弃用警告 ===
warnings.filterwarnings("ignore", category=DeprecationWarning)

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QFileDialog, QCheckBox, QMessageBox, QFrame,
                             QTableWidget, QTableWidgetItem, QHeaderView, QProgressBar,
                             QSizePolicy, QStackedWidget)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, qInstallMessageHandler, QtMsgType
from PyQt5.QtGui import QImage, QPixmap


# === 拦截并屏蔽 PyQt 底层 C++ 的 libpng 红色警告 ===
def suppress_qt_warnings(msg_type, msg_log_context, msg_string):
    if "libpng" in msg_string or "iCCP" in msg_string:
        return


qInstallMessageHandler(suppress_qt_warnings)

# --- 导入页面模块 ---
from page_records import RecordsPage
from page_settings import SettingsPage

# === 准确标记 Pillow 是否加载成功 ===
try:
    from PIL import Image, ImageDraw, ImageFont

    HAS_PIL = True
except ImportError:
    HAS_PIL = False
    logger.error("缺少 Pillow 库，请执行 pip install pillow，否则视频帧无法显示中文")

# 导入你的核心算法模块
try:
    from solution1218 import UnionPoleCounter
    from yolov8obbtorch import OBBDetector
except ImportError as e:
    logger.error(f"缺少算法模块: {e}")


    class OBBDetector:
        def __init__(self): self.ptName = "mock_model.pt"

        def predict(self, f): return [{'class': 'Drill', 'conf': 0.89, 'centerPoint': (300, 400),
                                       'xyxyxyxy': [280, 380, 320, 380, 320, 420, 280, 420]}]

        def drawbox(self, f, r):
            for det in r:
                pts = np.array(det['xyxyxyxy'], np.int32).reshape((-1, 1, 2))
                cv2.polylines(f, [pts], True, (0, 0, 255), 2)
            return f


    class UnionPoleCounter:
        def __init__(self): pass

        def update(self, idx, res): return {'union_count': idx // 50}

        def get_current_frame_data(self): return {}


# ==========================================
# 0. 自定义支持拖拽的输入框
# ==========================================
class DropLineEdit(QLineEdit):
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setPlaceholderText("请点击右侧选择或将 mp4/avi 视频拖入此处...")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            if file_path.lower().endswith(('.mp4', '.avi', '.mkv')):
                self.setText(file_path)
                self.file_dropped.emit(file_path)
            else:
                QMessageBox.warning(self, "格式不支持", "请拖入 .mp4, .avi 或 .mkv 视频文件！")


# ==========================================
# 1. 后台核心线程
# ==========================================
class DashboardProcessThread(QThread):
    raw_frame_signal = pyqtSignal(np.ndarray)
    processed_frame_signal = pyqtSignal(np.ndarray)
    progress_signal = pyqtSignal(int, int)
    table_data_signal = pyqtSignal(list)
    finished_signal = pyqtSignal(dict)
    error_signal = pyqtSignal(str)

    def __init__(self, video_path, enable_exclude):
        super().__init__()
        self.video_path = video_path
        self.enable_exclude = enable_exclude
        self._is_running = True
        self.algorithmID = "v3.3.9_Dashboard"
        self.modelID = "0313_best.pt"

    def run(self):
        try:
            model = OBBDetector()
            if hasattr(model, 'ptName'):
                self.modelID = os.path.basename(model.ptName)
            solution = UnionPoleCounter()

            cap = cv2.VideoCapture(self.video_path)
            if not cap.isOpened():
                self.error_signal.emit("无法打开视频文件！")
                return

            original_fps = cap.get(cv2.CAP_PROP_FPS)
            if original_fps <= 0 or math.isinf(original_fps):
                original_fps = 25
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            output_size = (1280, 720)

            # === 修改点：创建或寻找当前目录下的 runs 文件夹 ===
            base_dir = os.getcwd()  # 获取当前运行目录
            runs_dir = os.path.join(base_dir, "runs")
            os.makedirs(runs_dir, exist_ok=True)  # 如果没有 runs 文件夹，则自动创建

            video_stem = Path(self.video_path).stem
            # 将结果文件夹放入 runs 目录下
            out_dir = os.path.join(runs_dir, f"Result_{video_stem}_{datetime.now().strftime('%m%d_%H%M')}")
            os.makedirs(out_dir, exist_ok=True)

            out_video_path = os.path.join(out_dir, f"visualized_{os.path.basename(self.video_path)}")
            # ============================================

            video_writer = cv2.VideoWriter(
                out_video_path,
                cv2.VideoWriter_fourcc(*'mp4v'),
                original_fps,
                output_size
            )

            boundaries = None
            frame_counter = 0
            drill_count = 0

            thread_start_time = time.time()
            prev_time = thread_start_time

            while self._is_running:
                ret, frame = cap.read()
                if not ret: break

                curr_time = time.time()
                fps = 1.0 / (curr_time - prev_time) if (curr_time - prev_time) > 0 else 0
                prev_time = curr_time

                frame_resized = cv2.resize(frame, output_size)
                self.raw_frame_signal.emit(frame_resized.copy())

                if boundaries is None:
                    h, w = frame_resized.shape[:2]
                    b_conf = {'top': 0.1, 'bottom': 0.9, 'left': 0.1, 'right': 0.9}
                    boundaries = {'top': int(h * b_conf['top']), 'bottom': int(h * b_conf['bottom']),
                                  'left': int(w * b_conf['left']), 'right': int(w * b_conf['right'])}

                all_results = model.predict(np.array(frame_resized))
                valid_results, table_data = [], []

                for det in all_results:
                    cx, cy = det.get('centerPoint', (0, 0))
                    if self.enable_exclude and (
                            cy < boundaries['top'] or cy > boundaries['bottom'] or cx < boundaries['left'] or cx >
                            boundaries['right']):
                        continue
                    valid_results.append(det)
                    table_data.append({'frame': frame_counter, 'class': det.get('class', 'Drill'),
                                       'conf': f"{det.get('conf', 0) * 100:.2f}%", 'pos': f"[{cx:.1f}, {cy:.1f}]"})

                formatted_dets = [{'class': d.get('class'), 'conf': d.get('conf'), 'angle': d.get('angle'),
                                   'points': d.get('xyxyxyxy', []), 'centerPoint': d.get('centerPoint', (0, 0))} for d
                                  in valid_results]
                drill_count = solution.update(frame_counter, formatted_dets).get('union_count', 0)

                annotated = model.drawbox(frame_resized, valid_results)

                if self.enable_exclude:
                    overlay = annotated.copy()
                    cv2.rectangle(overlay, (0, 0), (output_size[0], boundaries['top']), (128, 128, 128), -1)
                    cv2.rectangle(overlay, (0, boundaries['bottom']), (output_size[0], output_size[1]), (128, 128, 128),
                                  -1)
                    cv2.addWeighted(overlay, 0.4, annotated, 0.6, 0, annotated)

                annotated = self._draw_chinese_overlay(annotated, fps, drill_count)

                video_writer.write(annotated)

                self.processed_frame_signal.emit(annotated.copy())
                self.table_data_signal.emit(table_data)
                self.progress_signal.emit(frame_counter, total_frames)
                frame_counter += 1

            cap.release()
            video_writer.release()

            total_time = time.time() - thread_start_time
            avg_fps = frame_counter / total_time if total_time > 0 else 0.0

            if self._is_running:
                result_info = {
                    "name": os.path.basename(self.video_path),
                    "date": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    "count": drill_count,
                    "fps": avg_fps,
                    "status": "归档成功",
                    "out_dir": out_dir
                }
                self.finished_signal.emit(result_info)

        except Exception as e:
            self.error_signal.emit(str(e))

    def _draw_chinese_overlay(self, frame, fps, drill_count):
        if not HAS_PIL:
            return frame
        h, w = frame.shape[:2]
        lines = [f"系统时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", f"算法版本: {self.algorithmID}",
                 f"处理帧率: {fps:.1f} FPS", f"钻杆总数: {drill_count}"]
        rgb_img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb_img)
        draw = ImageDraw.Draw(pil_img)
        try:
            font = ImageFont.truetype("msyh.ttc", 26)
        except IOError:
            try:
                font = ImageFont.truetype("simhei.ttf", 26)
            except IOError:
                font = ImageFont.load_default()
        initial_y = h - (len(lines) * 38) - 25
        for i, line in enumerate(lines): draw.text((30, initial_y + (i * 38)), line, font=font, fill=(255, 255, 255))
        return cv2.cvtColor(np.asarray(pil_img), cv2.COLOR_RGB2BGR)

    def stop(self):
        self._is_running = False


# ==========================================
# 2. UI 界面
# ==========================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.thread = None
        self.init_ui()
        self.apply_stylesheet()

    def init_ui(self):
        self.setWindowTitle("基于YOLOv26/OBB的井下退钻计数系统")
        self.resize(1400, 850)

        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout_main = QHBoxLayout(main_widget)
        layout_main.setContentsMargins(0, 0, 0, 0)
        layout_main.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 30, 0, 0)
        sidebar_layout.setSpacing(5)

        self.nav_buttons = []
        nav_configs = [("👁️ 检测程序", 0), ("📄 检测记录", 1), ("⚙️ 参数设置", 2)]

        for text, page_idx in nav_configs:
            btn = QPushButton(text)
            btn.setProperty("class", "navBtnActive" if page_idx == 0 else "navBtn")
            btn.clicked.connect(lambda checked, idx=page_idx: self.switch_page(idx))
            self.nav_buttons.append(btn)
            sidebar_layout.addWidget(btn)

        sidebar_layout.addStretch()
        layout_main.addWidget(sidebar)

        self.stacked_widget = QStackedWidget()
        self.stacked_widget.setObjectName("workArea")

        self.page_detection = self.create_detection_page()
        self.stacked_widget.addWidget(self.page_detection)

        self.page_records = RecordsPage()
        self.stacked_widget.addWidget(self.page_records)

        self.page_settings = SettingsPage()
        self.stacked_widget.addWidget(self.page_settings)

        layout_main.addWidget(self.stacked_widget)

    def create_detection_page(self):
        page = QWidget()
        work_layout = QVBoxLayout(page)
        work_layout.setContentsMargins(20, 20, 20, 20)
        work_layout.setSpacing(15)

        header_layout = QHBoxLayout()
        header_title = QLabel("基于YOLOv26/OBB的井下退钻计数系统")
        header_title.setObjectName("headerTitle")

        self.path_input = DropLineEdit()
        self.path_input.setFixedWidth(350)
        self.path_input.file_dropped.connect(self.preview_video)
        self.path_input.returnPressed.connect(lambda: self.preview_video(self.path_input.text()))

        self.btn_browse = QPushButton("📁")
        self.btn_browse.setObjectName("btnTool")
        self.btn_browse.clicked.connect(self.browse_file)

        self.cb_exclude = QCheckBox("启用边缘排除")
        self.cb_exclude.setChecked(True)

        self.btn_start = QPushButton("▶ 启动检测")
        self.btn_start.setObjectName("btnStart")
        self.btn_start.clicked.connect(self.toggle_process)

        header_layout.addWidget(header_title)
        header_layout.addStretch()
        header_layout.addWidget(self.path_input)
        header_layout.addWidget(self.btn_browse)
        header_layout.addWidget(self.cb_exclude)
        header_layout.addWidget(self.btn_start)
        work_layout.addLayout(header_layout)

        video_layout = QHBoxLayout()
        video_layout.setSpacing(15)
        self.video_raw = QLabel("原始视频流")
        self.video_raw.setObjectName("videoBox")
        self.video_raw.setAlignment(Qt.AlignCenter)
        self.video_raw.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        video_layout.addWidget(self.video_raw)

        self.video_processed = QLabel("实时推演流\n(等待载入...)")
        self.video_processed.setObjectName("videoBox")
        self.video_processed.setAlignment(Qt.AlignCenter)
        self.video_processed.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        video_layout.addWidget(self.video_processed)
        work_layout.addLayout(video_layout, stretch=5)

        progress_layout = QVBoxLayout()
        progress_layout.setSpacing(5)
        self.lbl_progress = QLabel("视频检测进度: 0%")
        self.lbl_progress.setObjectName("subTitle")
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(12)
        progress_layout.addWidget(self.lbl_progress)
        progress_layout.addWidget(self.progress_bar)
        work_layout.addLayout(progress_layout)

        table_layout = QVBoxLayout()
        lbl_table = QLabel("检测结果与位置信息")
        lbl_table.setObjectName("subTitle")
        table_layout.addWidget(lbl_table)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["当前帧号", "目标类别", "置信度", "中心坐标位置"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        table_layout.addWidget(self.table)

        work_layout.addLayout(table_layout, stretch=2)
        return page

    def switch_page(self, page_index):
        self.stacked_widget.setCurrentIndex(page_index)
        for i, btn in enumerate(self.nav_buttons):
            if i == page_index:
                btn.setProperty("class", "navBtnActive")
            else:
                btn.setProperty("class", "navBtn")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def apply_stylesheet(self):
        self.setStyleSheet("""
            #sidebar { background-color: #2B3643; }
            QPushButton[class="navBtn"] { background-color: transparent; color: #A0B2C6; border: none; text-align: left; padding: 15px 0px 15px 40px; font-size: 15px; font-weight: bold;}
            QPushButton[class="navBtn"]:hover { color: #FFFFFF; background-color: #364150; }
            QPushButton[class="navBtnActive"] { background-color: #364150; color: #E1B12C; border: none; border-left: 4px solid #E1B12C; text-align: left; padding: 15px 0px 15px 36px; font-size: 15px; font-weight: bold;}
            QStackedWidget { background-color: #F4F6F9; }
            #headerTitle { font-size: 20px; font-weight: bold; color: #333333; }
            #subTitle { font-size: 14px; font-weight: bold; color: #555555; margin-top: 10px;}
            QLineEdit { border: 1px solid #D0D0D0; border-radius: 4px; padding: 6px; font-size: 13px; background-color: #FFFFFF;}
            #btnTool { background-color: #FFFFFF; border: 1px solid #D0D0D0; border-radius: 4px; padding: 6px; }
            QCheckBox { font-size: 13px; color: #333333; margin-right: 15px;}
            #btnStart { background-color: #1A73E8; color: white; border: none; border-radius: 4px; padding: 8px 20px; font-weight: bold; font-size: 14px;}
            #btnStart:hover { background-color: #1557B0; }
            #btnStart[state="stop"] { background-color: #DC3545; }
            #videoBox { background-color: #000000; color: #666666; border: 1px solid #D0D0D0; border-radius: 6px; font-size: 16px;}
            QProgressBar { background-color: #E9ECEF; border-radius: 6px; border: none; }
            QProgressBar::chunk { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #4FACFE, stop:1 #00F2FE); border-radius: 6px; }
            QTableWidget { background-color: #FFFFFF; border: 1px solid #D0D0D0; border-radius: 4px; alternate-background-color: #F8F9FA;}
            QHeaderView::section { background-color: #FFFFFF; border: none; border-bottom: 1px solid #D0D0D0; padding: 8px; font-weight: bold; color: #333;}
        """)

    def browse_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择视频", "", "Videos (*.mp4 *.avi *.mkv)")
        if path:
            self.path_input.setText(path)
            self.preview_video(path)

    def preview_video(self, video_path):
        if not os.path.exists(video_path): return
        try:
            cap = cv2.VideoCapture(video_path)
            ret, frame = cap.read()
            if ret:
                self._render_image(frame, self.video_raw)
                self.video_processed.setText("视频已就绪，请点击右上角「启动检测」")
            cap.release()
        except Exception as e:
            logger.error(f"视频预览提取失败: {e}")

    def toggle_process(self):
        if self.thread is None or not self.thread.isRunning():
            video_path = self.path_input.text().strip()
            if not os.path.exists(video_path):
                QMessageBox.warning(self, "错误", "找不到视频文件！")
                return
            self.btn_start.setText("⏹ 停止检测")
            self.btn_start.setProperty("state", "stop")
            self.btn_start.style().polish(self.btn_start)
            self.table.setRowCount(0)

            self.thread = DashboardProcessThread(video_path, self.cb_exclude.isChecked())
            self.thread.raw_frame_signal.connect(self.update_raw_video)
            self.thread.processed_frame_signal.connect(self.update_processed_video)
            self.thread.progress_signal.connect(self.update_progress)
            self.thread.table_data_signal.connect(self.update_table)
            self.thread.finished_signal.connect(self.process_finished)
            self.thread.error_signal.connect(self.process_error)
            self.thread.start()
        else:
            self.thread.stop()
            self.thread.wait()
            self.reset_ui()

    def _render_image(self, cv_img, label_widget):
        rgb_img = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_img.shape
        qt_img = QImage(rgb_img.data, w, h, ch * w, QImage.Format_RGB888)
        pixmap = QPixmap.fromImage(qt_img).scaled(label_widget.width(), label_widget.height(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation)
        label_widget.setPixmap(pixmap)

    def update_raw_video(self, frame):
        self._render_image(frame, self.video_raw)

    def update_processed_video(self, frame):
        self._render_image(frame, self.video_processed)

    def update_progress(self, current, total):
        if total > 0:
            pct = int((current / total) * 100)
            self.progress_bar.setValue(pct)
            self.lbl_progress.setText(f"视频检测进度: {pct}% ({current}/{total})")

    def update_table(self, data_list):
        for data in data_list:
            self.table.insertRow(0)
            self.table.setItem(0, 0, QTableWidgetItem(str(data['frame'])))
            self.table.setItem(0, 1, QTableWidgetItem(str(data['class'])))
            self.table.setItem(0, 2, QTableWidgetItem(str(data['conf'])))
            self.table.setItem(0, 3, QTableWidgetItem(str(data['pos'])))
            if self.table.rowCount() > 100: self.table.removeRow(self.table.rowCount() - 1)

    def process_finished(self, result_dict):
        self.page_records.add_record(
            name=result_dict["name"],
            date=result_dict["date"],
            count=result_dict["count"],
            fps=result_dict["fps"],
            status=result_dict["status"]
        )

        QMessageBox.information(self, "完成",
                                f"检测程序已运行完毕！\n\n处理后的视频已自动保存至：\n{result_dict['out_dir']}")
        self.reset_ui()

    def process_error(self, msg):
        QMessageBox.critical(self, "错误", f"运行中出错:\n{msg}")
        self.reset_ui()

    def reset_ui(self):
        self.btn_start.setText("▶ 启动检测")
        self.btn_start.setProperty("state", "normal")
        self.btn_start.style().polish(self.btn_start)


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("🚀 正在初始化环境，准备启动 GUI 界面...")
    print("=" * 60)

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()

    print("✅ 界面启动成功！请在弹出的窗口中操作。(若需关闭，请直接关闭GUI界面窗口)\n")

    exit_code = app.exec_()

    print("\n" + "=" * 60)
    print("🛑 收到关闭信号，视觉分析系统界面已安全终止 (Killed)。")
    print("=" * 60 + "\n")

    sys.exit(exit_code)