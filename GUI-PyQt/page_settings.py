# page_settings.py
import os
import yaml
from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QGroupBox, QFormLayout,
                             QDoubleSpinBox, QSpinBox, QMessageBox)

CONFIG_FILE = "config.yaml"


class SettingsPage(QWidget):
    def __init__(self):
        super().__init__()
        self.current_config = self.load_config()
        self.init_ui()
        self.populate_data()

    def load_config(self):
        """加载本地的 config.yaml 文件"""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    return yaml.safe_load(f) or {}
            except Exception:
                return {}
        return {}

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(25)

        title = QLabel("⚙️ 系统算法与参数高级配置")
        title.setStyleSheet("font-size: 20px; font-weight: bold; color: #333333;")
        layout.addWidget(title)

        # ------------------------------------------------
        # 1. 深度学习模型推理参数
        # ------------------------------------------------
        group_model = QGroupBox("YOLOv8 模型推理参数")
        group_model.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #D0D0D0; border-radius: 6px; margin-top: 10px; padding-top: 15px;} QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #1A73E8;}")
        form_model = QFormLayout(group_model)
        form_model.setSpacing(15)

        self.spin_conf = QDoubleSpinBox()
        self.spin_conf.setRange(0.01, 1.0)
        self.spin_conf.setSingleStep(0.05)
        form_model.addRow("目标置信度阈值 (Conf Threshold):", self.spin_conf)

        self.spin_iou = QDoubleSpinBox()
        self.spin_iou.setRange(0.01, 1.0)
        self.spin_iou.setSingleStep(0.05)
        form_model.addRow("非极大值抑制阈值 (NMS IoU):", self.spin_iou)
        layout.addWidget(group_model)

        # ------------------------------------------------
        # 2. 核心追踪算法参数 (针对 UnionPoleCounter)
        # ------------------------------------------------
        group_track = QGroupBox("核心追踪与计数算法参数 (UnionPoleCounter)")
        group_track.setStyleSheet(group_model.styleSheet())
        form_track = QFormLayout(group_track)
        form_track.setSpacing(15)

        self.spin_dist = QDoubleSpinBox()
        self.spin_dist.setRange(10.0, 800.0)
        self.spin_dist.setSingleStep(10.0)
        form_track.addRow("目标匹配最大欧氏距离 (Euclidean Dist, 像素):", self.spin_dist)

        self.spin_angle = QDoubleSpinBox()
        self.spin_angle.setRange(0.0, 180.0)
        self.spin_angle.setSingleStep(5.0)
        form_track.addRow("状态判定角度阈值 (Angle Threshold, 度):", self.spin_angle)
        layout.addWidget(group_track)

        # ------------------------------------------------
        # 3. 画面边缘排除比例
        # ------------------------------------------------
        group_bound = QGroupBox("画面边缘排除区域比例 (防边缘截断误检)")
        group_bound.setStyleSheet(group_model.styleSheet())
        form_bound = QFormLayout(group_bound)
        form_bound.setSpacing(15)

        self.spin_top = QDoubleSpinBox()
        self.spin_top.setRange(0.0, 0.5)
        self.spin_top.setSingleStep(0.05)
        form_bound.addRow("顶部排除比例 (Top):", self.spin_top)

        self.spin_bottom = QDoubleSpinBox()
        self.spin_bottom.setRange(0.5, 1.0)
        self.spin_bottom.setSingleStep(0.05)
        form_bound.addRow("底部排除比例 (Bottom):", self.spin_bottom)
        layout.addWidget(group_bound)

        layout.addStretch()

        # ------------------------------------------------
        # 保存按钮
        # ------------------------------------------------
        btn_layout = QHBoxLayout()
        btn_save = QPushButton("💾 保存配置并写入 YAML")
        btn_save.setStyleSheet("""
            QPushButton { background-color: #1A73E8; color: white; border: none; border-radius: 4px; padding: 10px 30px; font-weight: bold; font-size: 14px;}
            QPushButton:hover { background-color: #1557B0; }
        """)
        btn_save.clicked.connect(self.save_settings)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_save)
        layout.addLayout(btn_layout)

    def populate_data(self):
        """将 YAML 配置文件中的数据映射到 UI 控件，若不存在则使用默认值"""
        algo_conf = self.current_config.get('algorithm', {})
        self.spin_conf.setValue(algo_conf.get('conf_thresh', 0.50))
        self.spin_iou.setValue(algo_conf.get('iou_thresh', 0.45))
        self.spin_dist.setValue(algo_conf.get('euclidean_dist', 150.0))
        self.spin_angle.setValue(algo_conf.get('angle_thresh', 30.0))

        bound_conf = self.current_config.get('boundaries', {})
        self.spin_top.setValue(bound_conf.get('top', 0.1))
        self.spin_bottom.setValue(bound_conf.get('bottom', 0.9))

    def save_settings(self):
        """读取控件的值并覆写 config.yaml 文件"""
        # 保证基本的结构存在
        if 'algorithm' not in self.current_config:
            self.current_config['algorithm'] = {}
        if 'boundaries' not in self.current_config:
            self.current_config['boundaries'] = {}

        # 获取数值
        self.current_config['algorithm']['conf_thresh'] = self.spin_conf.value()
        self.current_config['algorithm']['iou_thresh'] = self.spin_iou.value()
        self.current_config['algorithm']['euclidean_dist'] = self.spin_dist.value()
        self.current_config['algorithm']['angle_thresh'] = self.spin_angle.value()

        self.current_config['boundaries']['top'] = self.spin_top.value()
        self.current_config['boundaries']['bottom'] = self.spin_bottom.value()

        # 写入 config.yaml (确保格式优美，支持中文)
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                yaml.dump(self.current_config, f, allow_unicode=True, default_flow_style=False, sort_keys=False)
            QMessageBox.information(self, "保存成功",
                                    "高级参数配置已成功保存至 config.yaml！\n\n核心推演算法将在下一次启动视频流时应用新参数。")
        except Exception as e:
            QMessageBox.critical(self, "保存失败", f"写入配置文件失败：{e}")