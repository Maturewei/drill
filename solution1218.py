from datetime import datetime
from pathlib import Path

import yaml


def load_config():
    # 获取当前脚本所在目录
    script_dir = Path(__file__).parent
    config_path = script_dir / "config.yaml"

    try:
        with open(config_path, 'r', encoding='utf-8') as file:
            config = yaml.safe_load(file)
            return config
    except FileNotFoundError:
        print(f"错误：配置文件 {config_path} 未找到")
        exit(1)
    except yaml.YAMLError as e:
        print(f"配置文件解析错误: {e}")
        exit(1)


config = load_config()

import logging

logger = logging.getLogger(__name__)

import numpy as np
from collections import deque


class RobustPoleCounter:
    """优化的位移法计数器 - 移除历史数据增强功能，但保持原始接口"""

    def __init__(self,
                 cooldown_frames=config['counting']['displacement']['cooldown_frames'],
                 displacement_threshold=config['counting']['displacement']['displacement_threshold'],
                 min_consecutive_frames=config['counting']['displacement']['min_consecutive_frames'],
                 overlap_threshold=config['counting']['displacement']['overlap_threshold'],
                 detection_gap_threshold=config['counting']['displacement']['detection_gap_threshold'],
                 pole_conf_threshold=config['counting']['displacement']['pole_conf_threshold'],
                 person_pole_conf_threshold=config['counting']['displacement']['person_pole_conf_threshold'],
                 history_depth=config['counting']['displacement']['history_depth']):

        # 计数器状态
        self.count = 0
        self.last_trigger_frame = -999999
        self.last_person_pole_detection_frame = -1
        self.person_pole_points_history = deque(maxlen=10)  # 只保留位移计算所需的历史

        # 检测连续性跟踪
        self.consecutive_valid_frames = 0
        self.last_pole_detection_frame = -1
        self.current_detailed_data = {}

        # 检测有效性历史
        self.validity_history = deque(maxlen=30)

        # 检测参数
        self.cooldown_frames = cooldown_frames
        self.displacement_threshold = displacement_threshold
        self.min_consecutive_frames = min_consecutive_frames
        self.overlap_threshold = overlap_threshold
        self.detection_gap_threshold = detection_gap_threshold
        self.pole_conf_threshold = pole_conf_threshold
        self.person_pole_conf_threshold = person_pole_conf_threshold

        # 当前状态
        self.state = "idle"
        self.current_frame_data = {}
        self.frame_index = 0
        self.cooldown_counter = 0

        # 当前检测数据
        self.current_detection_data = {
            'valid_pole': False,
            'pole_x': 0, 'pole_y': 0, 'pole_angle': 0,
            'valid_person_pole': False,
            'person_pole_x': 0, 'person_pole_y': 0,
            'overlap': 0,
            'person_pole_displacement': 0
        }

        # 触发帧数据记录
        self.trigger_frame_data = None
        self.in_cooldown = False

    def _extract_detection_data(self, detections, target_class):
        """
        提取检测数据 - 只使用原始数据，不增强
        """
        if not detections:
            return None

        valid_dets = [d for d in detections if d.get('class') == target_class]
        if not valid_dets:
            return None

        best_det = max(valid_dets, key=lambda x: x.get('conf', 0))
        points = best_det.get('xyxyxyxy', [])

        # 使用centerPoint获取中心点
        center_point = best_det.get('centerPoint', (0, 0))
        center_x, center_y = center_point

        # 计算宽高
        width, height = self._calculate_bbox_dimensions(points)

        return {
            'x': float(center_x),
            'y': float(center_y),
            'w': float(width),
            'h': float(height),
            'angle': float(best_det.get('angle', 0)),
            'points': points,
            'conf': float(best_det.get('conf', 0)),
            'class': target_class,
            'centerPoint': center_point
        }

    def update(self, frame_idx, detections):
        """处理检测结果并更新计数器"""
        self.frame_index = frame_idx
        self.in_cooldown = (self.cooldown_counter > 0)

        # 冷却期处理
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1
            # 冷却期内重置检测数据
            self._reset_detection_data()
            return self.count, None

        # 解析检测结果
        pole_detections = [d for d in detections if
                           d.get('class') == 'pole' and d.get('conf', 0) >= self.pole_conf_threshold]
        person_pole_detections = [d for d in detections if d.get('class') == 'person_pole' and d.get('conf',
                                                                                                     0) >= self.person_pole_conf_threshold]

        # 提取当前帧的检测数据
        main_pole = self._extract_detection_data(pole_detections, 'pole')
        main_person_pole = self._extract_detection_data(person_pole_detections, 'person_pole')

        # 检查数据的有效性
        valid_pole = self._is_valid_detection(main_pole, self.pole_conf_threshold)
        valid_person_pole = self._is_valid_detection(main_person_pole, self.person_pole_conf_threshold)

        # 记录人抱杆位置用于位移计算
        if valid_person_pole:
            detection_gap = self.frame_index - self.last_person_pole_detection_frame
            if detection_gap > self.detection_gap_threshold and self.last_person_pole_detection_frame != -1:
                self.person_pole_points_history.clear()

            self.last_person_pole_detection_frame = self.frame_index
            self.person_pole_points_history.append({
                'x': main_person_pole['x'],
                'y': main_person_pole['y'],
                'frame': self.frame_index
            })

        # 计算重叠度和位移
        overlap = 0.0
        person_pole_displacement = 0.0

        if valid_pole and valid_person_pole:
            # 将旋转框转换为轴对齐边界框计算IoU
            pole_bbox = self._rotated_box_to_bbox(
                main_pole['x'], main_pole['y'],
                main_pole['w'], main_pole['h'],
                main_pole['angle']
            )
            person_pole_bbox = self._rotated_box_to_bbox(
                main_person_pole['x'], main_person_pole['y'],
                main_person_pole['w'], main_person_pole['h'],
                main_person_pole['angle']
            )

            # 计算IoU
            overlap = self._bbox_overlap(pole_bbox, person_pole_bbox)

            # 计算人抱杆绝对位移
            person_pole_displacement = self._calculate_person_pole_displacement(main_person_pole)

        # 判断当前帧是否满足条件
        current_valid = (valid_pole and valid_person_pole and
                         overlap > self.overlap_threshold)

        # 更新连续有效帧数
        self.validity_history.append(1 if current_valid else 0)

        if current_valid:
            self.consecutive_valid_frames += 1
        else:
            # 灵活的连续帧判断
            recent_valid_count = sum(list(self.validity_history)[-3:])
            if recent_valid_count >= 1:
                self.consecutive_valid_frames = max(1, self.consecutive_valid_frames)
            else:
                self.consecutive_valid_frames = 0

        cooldown_left = max(0, self.cooldown_frames - (self.frame_index - self.last_trigger_frame))
        event = None

        if cooldown_left == 0 and self.consecutive_valid_frames >= self.min_consecutive_frames:
            recent_frames = list(self.validity_history)[-5:] if len(self.validity_history) >= 5 else list(
                self.validity_history)
            if len(recent_frames) >= 2 and sum(recent_frames) >= 2:
                # 计数触发
                self.count += 1
                self.last_trigger_frame = self.frame_index
                self.state = "confirmed"
                self.cooldown_counter = self.cooldown_frames
                self.consecutive_valid_frames = 0

                # 保存触发帧数据
                self.trigger_frame_data = self._create_trigger_frame_data(
                    valid_pole, valid_person_pole,
                    main_pole, main_person_pole,
                    overlap, person_pole_displacement
                )

                event = {
                    "frame": int(self.frame_index),
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
                    "count": int(self.count),
                    "trigger_frame": int(self.frame_index),
                    "method": "displacement_based"
                }
            else:
                self.state = "potential"
        elif cooldown_left > 0:
            self.state = "cooldown"
        else:
            self.state = "idle" if not current_valid else "potential"

        # 更新当前帧的检测数据
        self._update_detection_data(
            valid_pole, valid_person_pole,
            main_pole, main_person_pole,
            overlap, person_pole_displacement
        )

        return self.count, event

    def _reset_detection_data(self):
        """重置检测数据"""
        self.current_detection_data = {
            'valid_pole': False,
            'pole_x': 0, 'pole_y': 0, 'pole_angle': 0,
            'valid_person_pole': False,
            'person_pole_x': 0, 'person_pole_y': 0,
            'overlap': 0,
            'person_pole_displacement': 0
        }

    def _update_detection_data(self, valid_pole, valid_person_pole,
                               pole_data, person_pole_data, overlap, displacement):
        """更新检测数据"""
        # 钻杆数据
        if valid_pole and pole_data:
            self.current_detection_data.update({
                'pole_x': pole_data['x'],
                'pole_y': pole_data['y'],
                'pole_angle': pole_data.get('angle', 0),
                'valid_pole': True
            })
        else:
            self.current_detection_data.update({
                'pole_x': 0, 'pole_y': 0, 'pole_angle': 0, 'valid_pole': False
            })

        # 人抱杆数据
        if valid_person_pole and person_pole_data:
            self.current_detection_data.update({
                'person_pole_x': person_pole_data['x'],
                'person_pole_y': person_pole_data['y'],
                'valid_person_pole': True
            })
        else:
            self.current_detection_data.update({
                'person_pole_x': 0, 'person_pole_y': 0, 'valid_person_pole': False
            })

        # 重叠度和位移
        self.current_detection_data.update({
            'overlap': overlap,
            'person_pole_displacement': displacement
        })

    def get_detection_data(self):
        """获取当前帧的检测数据"""
        return self.current_detection_data.copy()

    def get_raw_detection_data(self):
        """
        为了保持接口兼容，返回当前帧的检测数据
        由于我们已经移除了历史数据增强，所以原始数据和当前数据相同
        """
        # 返回与get_detection_data相同的数据，但添加is_raw标记
        data = self.current_detection_data.copy()
        data['is_raw'] = True
        return data

    # 辅助方法保持不变
    def _calculate_center(self, points):
        """计算检测框的中心点"""
        if isinstance(points, dict) and 'centerPoint' in points:
            center_point = points['centerPoint']
            return center_point[0], center_point[1]

        if isinstance(points, list) and len(points) == 8:
            xs = [points[i] for i in range(0, 8, 2)]
            ys = [points[i] for i in range(1, 8, 2)]
            center_x = sum(xs) / len(xs)
            center_y = sum(ys) / len(ys)
            return center_x, center_y
        return 0, 0

    def _calculate_bbox_dimensions(self, points):
        """计算检测框的宽度和高度"""
        if isinstance(points, list) and len(points) == 8:
            xs = [points[i] for i in range(0, 8, 2)]
            ys = [points[i] for i in range(1, 8, 2)]
        else:
            return 0, 0

        width = max(xs) - min(xs) if xs else 0
        height = max(ys) - min(ys) if ys else 0
        return width, height

    def _rotated_box_to_bbox(self, cx, cy, w, h, angle_deg):
        """将旋转框转换为轴对齐的边界框"""
        angle_rad = np.radians(angle_deg)
        cos_theta = np.cos(angle_rad)
        sin_theta = np.sin(angle_rad)

        half_w = w / 2
        half_h = h / 2

        vertices = [
            (-half_w, -half_h),
            (half_w, -half_h),
            (half_w, half_h),
            (-half_w, half_h)
        ]

        rotated_vertices = []
        for x, y in vertices:
            rx = x * cos_theta - y * sin_theta + cx
            ry = x * sin_theta + y * cos_theta + cy
            rotated_vertices.append((rx, ry))

        x_coords = [v[0] for v in rotated_vertices]
        y_coords = [v[1] for v in rotated_vertices]

        x1, x2 = min(x_coords), max(x_coords)
        y1, y2 = min(y_coords), max(y_coords)

        return (x1, y1, x2, y2)

    def _bbox_overlap(self, box1, box2):
        """计算两个边界框的交并比（IoU）"""
        x1, y1, x2, y2 = box1
        x3, y3, x4, y4 = box2

        inter_x1 = max(x1, x3)
        inter_y1 = max(y1, y3)
        inter_x2 = min(x2, x4)
        inter_y2 = min(y2, y4)

        inter_area = max(0, inter_x2 - inter_x1) * max(0, inter_y2 - inter_y1)
        area1 = (x2 - x1) * (y2 - y1)
        area2 = (x4 - x3) * (y4 - y3)
        union_area = area1 + area2 - inter_area

        if union_area == 0:
            return 0
        return inter_area / union_area

    def _calculate_person_pole_displacement(self, current_person_pole_data):
        """计算人抱杆的绝对位移"""
        if current_person_pole_data is None or not self.person_pole_points_history:
            return 0.0

        current_x, current_y = current_person_pole_data['x'], current_person_pole_data['y']
        max_displacement = 0.0

        for hist_data in self.person_pole_points_history:
            if hist_data is not None:
                hist_x, hist_y = hist_data['x'], hist_data['y']
                displacement = np.sqrt((current_x - hist_x) ** 2 + (current_y - hist_y) ** 2)
                max_displacement = max(max_displacement, displacement)

        return max_displacement

    def _is_valid_detection(self, data, threshold):
        """检查检测数据是否有效"""
        return (data is not None and
                data.get('conf', 0) >= threshold)

    def _create_trigger_frame_data(self, valid_pole, valid_person_pole,
                                   pole_data, person_pole_data,
                                   overlap, displacement):
        """创建触发帧数据记录"""
        trigger_data = {
            'pole_x': 0, 'pole_y': 0, 'pole_angle': 0, 'valid_pole': valid_pole,
            'person_pole_x': 0, 'person_pole_y': 0, 'valid_person_pole': valid_person_pole,
            'overlap': overlap, 'person_pole_displacement': displacement
        }

        if valid_pole and pole_data:
            trigger_data.update({
                'pole_x': pole_data['x'],
                'pole_y': pole_data['y'],
                'pole_angle': pole_data.get('angle', 0)
            })

        if valid_person_pole and person_pole_data:
            trigger_data.update({
                'person_pole_x': person_pole_data['x'],
                'person_pole_y': person_pole_data['y']
            })

        return trigger_data

    def get_trigger_frame_data(self):
        """获取触发帧数据（用于分析）"""
        return self.trigger_frame_data.copy() if self.trigger_frame_data else None


class AngleBasedCounter:
    """优化的角度法计数器 - 使用文档2的极值计算，并添加与RobustPoleCounter一致的历史增强策略"""

    def __init__(self,
                 cooldown_frames=config['counting']['angle']['cooldown_frames'],
                 angle_threshold=config['counting']['angle']['angle_threshold'],
                 window_size=config['counting']['angle']['window_size'],
                 distance_threshold=config['counting']['angle']['distance_threshold'],
                 history_depth=config['counting']['angle']['history_depth'],
                 min_front_frames=config['counting']['angle']['min_front_frames'],
                 min_back_frames=config['counting']['angle']['min_back_frames'],
                 conf_threshold=config['counting']['angle']['conf_threshold'],
                 # 新增与RobustPoleCounter一致的增强参数
                 detection_gap_threshold=config['counting']['displacement']['detection_gap_threshold']):
        """
        初始化角度变化计数器，添加与RobustPoleCounter一致的增强策略
        """
        # 计数器状态
        self.count = 0
        self.cooldown_counter = 0
        self.last_trigger_frame = 0
        self.state = "idle"
        self.conf_threshold = conf_threshold

        # 检测参数 - 与RobustPoleCounter保持一致
        self.cooldown_frames = cooldown_frames
        self.angle_threshold = angle_threshold
        self.distance_threshold = distance_threshold
        self.min_front_frames = min_front_frames
        self.min_back_frames = min_back_frames
        self.detection_gap_threshold = detection_gap_threshold  # 新增参数

        # 历史记录 - 增强历史数据管理
        self.history = deque(maxlen=window_size)  # 检测存在性记录 (0/1)
        self.angle_history = deque(maxlen=window_size)  # 角度值历史
        self.points_history = deque(maxlen=history_depth)  # 位置坐标历史

        # 新增：与RobustPoleCounter一致的增强历史
        self.pole_history = deque(maxlen=history_depth)  # 钻杆检测历史（用于增强）
        self.last_pole_detection_frame = -1  # 上次检测到钻杆的帧索引

        # 辅助变量
        self.last_points = None
        self.last_center = None
        self.last_angle = None

        # 当前帧数据
        self.current_frame_data = {}
        self.angle_detection_data = {
            'angle_valid_detection': False,
            'current_angle': 0,
            'angle_change': 0
        }

        # 新增：原始检测数据存储（用于Excel对应）
        self.raw_detection_data = {
            'valid_pole': False,
            'pole_x': 0,
            'pole_y': 0,
            'pole_angle': 0,
            'is_raw': True
        }

        self.frame_index = 0

    def _enhance_detection_with_history(self, current_pole):
        """
        使用历史数据增强当前检测 - 与RobustPoleCounter保持完全一致的策略

        参数:
            current_pole: 当前帧的钻杆检测数据

        返回:
            增强后的钻杆检测数据
        """
        enhanced_pole = current_pole

        # 与RobustPoleCounter完全一致的增强逻辑
        if current_pole is None and self.pole_history:
            for hist_data in reversed(self.pole_history):
                if hist_data is not None:
                    enhanced_pole = hist_data.copy()
                    # 降低历史数据的置信度，与RobustPoleCounter一致
                    enhanced_pole['conf'] *= 0.9
                    break

        return enhanced_pole

    def _extract_raw_detection_data(self, detections, target_class):
        """
        提取原始检测数据（不增强）- 用于Excel对应

        参数:
            detections: 检测结果列表
            target_class: 目标类别

        返回:
            原始检测数据字典
        """
        if not detections:
            return None

        valid_dets = [d for d in detections if d.get('class') == target_class]
        if not valid_dets:
            return None

        best_det = max(valid_dets, key=lambda x: x.get('conf', 0))
        points = best_det.get('xyxyxyxy', [])

        # 使用centerPoint获取中心点
        center_point = best_det.get('centerPoint', (0, 0))
        center_x, center_y = center_point

        return {
            'x': float(center_x),
            'y': float(center_y),
            'angle': float(best_det.get('angle', 0)),
            'points': points,
            'conf': float(best_det.get('conf', 0)),
            'class': target_class,
            'centerPoint': center_point
        }

    def update(self, frame_idx, detections):
        """
        处理检测结果并更新计数器，返回事件字典或None
        """
        self.frame_index = frame_idx
        event = None

        self._update_raw_detection_data(detections)

        # 冷却期处理
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1
            self.history.append(0)
            self.angle_history.append(None)
            self.state = "cooldown"
            self._update_frame_data(frame_idx, False, 0, 0, 0, 0, 0)
            return None

        # 过滤钻杆类别，使用角度法专用置信度阈值
        valid_detections = [d for d in detections if
                            d.get('class') == 'pole' and
                            d.get('conf', 0) >= self.conf_threshold]

        angle_valid_detection = len(valid_detections) > 0
        current_angle = 0

        if valid_detections:
            # 跟踪位置一致性的主检测
            main_det = self._track_points(valid_detections)
            current_angle = main_det.get('angle', 0)
            self.last_angle = current_angle
            self.last_center = main_det['center']

            # 更新位置历史
            if self.last_center is not None:
                self.points_history.append(self.last_center)
        else:
            self.last_angle = None
            self.last_center = None

        # 更新历史记录
        if self.last_angle is not None:
            self.angle_history.append(self.last_angle)
            self.history.append(1)
            self.last_points = self.last_center
        else:
            self.angle_history.append(None)
            self.history.append(0)

        # 角度变化计算 - 使用文档2的极值计算方法
        angle_change = 0

        # 仅在非冷却期且数据充足时判断
        if self.cooldown_counter == 0 and len(self.history) >= 30:
            # 获取前15帧数据
            front_frames = list(self.history)[:15]
            front_angles = [a for a in list(self.angle_history)[:15] if a is not None]

            # 获取后15帧数据
            back_frames = list(self.history)[15:30]
            back_angles = [a for a in list(self.angle_history)[15:30] if a is not None]

            # 前后帧有效性检查
            if (sum(front_frames) >= self.min_front_frames and
                    sum(back_frames) >= self.min_back_frames and
                    len(front_angles) >= 3 and len(back_angles) >= 3):

                # 使用文档2的极值计算方法
                angle_change = abs(min(front_angles) - max(back_angles))

                # 角度变化超过阈值时触发计数
                if angle_change >= self.angle_threshold:
                    self.count += 1
                    self.cooldown_counter = self.cooldown_frames
                    self.last_trigger_frame = frame_idx
                    self.state = "confirmed"

                    event = {
                        "frame": int(frame_idx),
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
                        "count": int(self.count),
                        "trigger_frame": int(frame_idx),
                        "angle_change": float(angle_change),
                        "method": "angle_based"
                    }

                    # 清空位置历史
                    self.points_history.clear()

        # 更新当前帧数据
        self._update_frame_data(
            frame_idx, angle_valid_detection, current_angle,
            angle_change, self.count, 0, 0
        )

        return event

    def _update_raw_detection_data(self, detections):
        """更新原始检测数据（确保与视频帧检测框对应）"""
        valid_detections = [d for d in detections if
                            d.get('class') == 'pole' and
                            d.get('conf', 0) >= self.conf_threshold]

        if valid_detections:
            main_pole = self._extract_raw_detection_data(valid_detections, 'pole')
            if main_pole:
                center_point = main_pole.get('centerPoint', (0, 0))
                self.raw_detection_data = {
                    'valid_pole': True,
                    'pole_x': center_point[0],
                    'pole_y': center_point[1],
                    'pole_angle': main_pole.get('angle', 0),
                    'is_raw': True
                }
                return

        # 无有效检测时重置
        self.raw_detection_data = {
            'valid_pole': False,
            'pole_x': 0,
            'pole_y': 0,
            'pole_angle': 0,
            'is_raw': True
        }

    def _update_frame_data(self, frame_idx, angle_valid_detection, current_angle,
                           angle_change, angle_count, pole_x, pole_y):
        """更新当前帧的检测数据 - 使用原始数据确保Excel对应"""
        # 使用原始检测数据确保与视频帧对应
        raw_data = self.raw_detection_data

        self.angle_detection_data = {
            'angle_valid_detection': raw_data['valid_pole'],  # 使用原始有效性
            'current_angle': raw_data['pole_angle'],  # 使用原始角度
            'angle_change': angle_change,
            'pole_x': raw_data['pole_x'],  # 使用原始坐标
            'pole_y': raw_data['pole_y'],
        }

        self.current_frame_data = {
            'frame': frame_idx,
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
            'pole_x': raw_data['pole_x'],  # 关键：使用原始坐标
            'pole_y': raw_data['pole_y'],
            'angle': raw_data['pole_angle'],  # 关键：使用原始角度
            'person_pole_x': 0,
            'person_pole_y': 0,
            'valid_pole': raw_data['valid_pole'],  # 关键：使用原始有效性
            'valid_person_pole': False,
            'overlap': 0,
            'displacement': 0,
            'angle_valid_detection': raw_data['valid_pole'],  # 关键：使用原始有效性
            'angle_change': angle_change,
            'pp_count': 0,
            'angle_count': angle_count,
            'union_count': 0,
            'window_status': "等待触发",
            'window_fill_percent': 0
        }

    def get_raw_detection_data(self):
        """获取原始检测数据（用于Excel对应）"""
        return self.raw_detection_data.copy()

    def get_angle_detection_data(self):
        """获取角度法检测数据"""
        return self.angle_detection_data.copy()

    def get_current_frame_data(self):
        """获取当前帧的完整数据"""
        return self.current_frame_data.copy()

    def get_counts(self):
        """获取当前计数"""
        return {
            'angle_count': self.count,
            'state': self.state,
            'cooldown_left': self.cooldown_counter
        }

    # 保持原有的辅助方法不变
    def reset(self):
        """重置计数器状态"""
        self.count = 0
        self.cooldown_counter = 0
        self.last_trigger_frame = 0
        self.state = "idle"
        self.history.clear()
        self.angle_history.clear()
        self.points_history.clear()
        self.pole_history.clear()
        self.last_points = None
        self.last_center = None
        self.last_angle = None
        self.current_frame_data = {}
        self.angle_detection_data = {
            'angle_valid_detection': False,
            'current_angle': 0,
            'angle_change': 0
        }
        self.raw_detection_data = {
            'valid_pole': False,
            'pole_x': 0,
            'pole_y': 0,
            'pole_angle': 0,
            'is_raw': True
        }
        self.last_pole_detection_frame = -1

    def _calc_min_distance(self, center):
        """计算指定位置与历史位置的最小距离"""
        min_distance = float('inf')

        if not self.points_history:
            return min_distance

        for hist_pos in self.points_history:
            dist = np.sqrt(
                (center[0] - hist_pos[0]) ** 2 +
                (center[1] - hist_pos[1]) ** 2
            )
            if dist < min_distance:
                min_distance = dist

        return min_distance

    def _calculate_center(self, points):
        """计算检测框的中心点"""
        if isinstance(points, dict) and 'centerPoint' in points:
            center_point = points['centerPoint']
            return center_point[0], center_point[1]

        if isinstance(points, list) and len(points) == 8:
            xs = [points[i] for i in range(0, 8, 2)]
            ys = [points[i] for i in range(1, 8, 2)]
            center_x = sum(xs) / len(xs)
            center_y = sum(ys) / len(ys)
            return center_x, center_y
        return 0, 0

    def _track_points(self, valid_detections):
        """跟踪位置一致性的检测选择逻辑"""
        for det in valid_detections:
            center_x, center_y = self._calculate_center(det)
            det['center'] = (center_x, center_y)
            det['distance'] = self._calc_min_distance((center_x, center_y))

        points_candidates = [
            d for d in valid_detections
            if d['distance'] <= self.distance_threshold
        ]

        if points_candidates:
            return max(points_candidates, key=lambda x: x['conf'])
        else:
            return max(valid_detections, key=lambda x: x['conf'])


class UnionCounterWindow:
    """优化的联合计数窗口管理器 - 添加角度法触发后的宽松逻辑"""

    def __init__(self,
                 window_size=config['counting']['union']['window_size'],
                 cooldown_frames=config['counting']['union']['cooldown_frames'],
                 angle_trigger_window_size=config['counting']['union']['angle_trigger_window_size']):
        self.window_size = window_size
        self.cooldown_frames = cooldown_frames
        self.cooldown_counter = 0

        # 触发事件窗口
        self.trigger_window = deque(maxlen=window_size)

        # 新增：角度法触发后的宽松判断窗口
        self.angle_trigger_window = deque(maxlen=angle_trigger_window_size)  # 最近N帧检测数据
        self.angle_triggered = False
        self.angle_trigger_frame = -1
        self.angle_trigger_cooldown = 200  # 角度法触发后的判断窗口大小

        # 计数状态
        self.union_count = 0
        self.last_union_trigger_frame = -999999

        # 可视化状态
        self.window_status = "等待触发"
        self.trigger_events = []

        # 统计信息
        self.displacement_triggers_in_window = 0
        self.angle_triggers_in_window = 0
        self.window_fill_percent = 0

        # 新增：宽松触发统计
        self.relaxed_triggers = 0

    def reset(self):
        """重置窗口状态"""
        self.trigger_window.clear()
        self.angle_trigger_window.clear()
        self.union_count = 0
        self.last_union_trigger_frame = -999999
        self.cooldown_counter = 0
        self.angle_triggered = False
        self.angle_trigger_frame = -1
        self.window_status = "等待触发"
        self.trigger_events.clear()
        self.displacement_triggers_in_window = 0
        self.angle_triggers_in_window = 0
        self.window_fill_percent = 0
        self.relaxed_triggers = 0

    def _calculate_frame_iou(self, frame_data1, frame_data2):
        """计算两帧之间的交并比（跨帧计算）"""
        try:
            # 提取两帧的检测框数据
            if (frame_data1.get('valid_pole', False) and
                    frame_data1.get('valid_person_pole', False) and
                    frame_data2.get('valid_pole', False) and
                    frame_data2.get('valid_person_pole', False)):
                # 使用位移法计数器中的bbox_overlap方法计算IoU
                # 这里简化实现，实际应该调用RobustPoleCounter中的方法
                pole_bbox1 = self._get_pole_bbox(frame_data1)
                person_pole_bbox1 = self._get_person_pole_bbox(frame_data1)
                pole_bbox2 = self._get_pole_bbox(frame_data2)
                person_pole_bbox2 = self._get_person_pole_bbox(frame_data2)

                # 计算四种组合的IoU，取最大值
                iou1 = self._bbox_overlap(pole_bbox1, person_pole_bbox2)
                iou2 = self._bbox_overlap(pole_bbox2, person_pole_bbox1)
                iou3 = self._bbox_overlap(pole_bbox1, person_pole_bbox1)
                iou4 = self._bbox_overlap(pole_bbox2, person_pole_bbox2)

                return max(iou1, iou2, iou3, iou4)
        except Exception as e:
            print(f"计算IoU时出错: {e}")
        return 0.0

    def _get_pole_bbox(self, frame_data):
        """从帧数据中提取钻杆边界框"""
        # 简化的边界框计算，实际应该使用RobustPoleCounter中的方法
        x = frame_data.get('pole_x', 0)
        y = frame_data.get('pole_y', 0)
        # 假设固定大小的边界框
        return (x - 20, y - 20, x + 20, y + 20)

    def _get_person_pole_bbox(self, frame_data):
        """从帧数据中提取人抱杆边界框"""
        x = frame_data.get('person_pole_x', 0)
        y = frame_data.get('person_pole_y', 0)
        # 假设固定大小的边界框
        return (x - 30, y - 30, x + 30, y + 30)

    def _bbox_overlap(self, box1, box2):
        """计算两个边界框的交并比（IoU）"""
        x1, y1, x2, y2 = box1
        x3, y3, x4, y4 = box2

        inter_x1 = max(x1, x3)
        inter_y1 = max(y1, y3)
        inter_x2 = min(x2, x4)
        inter_y2 = min(y2, y4)

        inter_area = max(0, inter_x2 - inter_x1) * max(0, inter_y2 - inter_y1)
        area1 = (x2 - x1) * (y2 - y1)
        area2 = (x4 - x3) * (y4 - y3)
        union_area = area1 + area2 - inter_area

        if union_area == 0:
            return 0
        return inter_area / union_area

    def _check_relaxed_condition(self, current_frame_data):
        """检查角度法触发后的宽松条件"""
        if not self.angle_triggered:
            return False

        # 检查是否在角度法触发后的窗口期内
        frames_since_angle_trigger = len(self.angle_trigger_window)
        if frames_since_angle_trigger > self.angle_trigger_cooldown:
            self.angle_triggered = False
            return False

        # 添加当前帧数据到角度触发窗口
        self.angle_trigger_window.append(current_frame_data)

        # 检查最近5帧中是否有两种标签
        has_pole = any(frame.get('valid_pole', False) for frame in self.angle_trigger_window)
        has_person_pole = any(frame.get('valid_person_pole', False) for frame in self.angle_trigger_window)

        if not (has_pole and has_person_pole):
            return False

        # 跨帧计算交并比
        max_iou = 0.0
        for i, frame1 in enumerate(self.angle_trigger_window):
            for j, frame2 in enumerate(self.angle_trigger_window):
                if i != j:  # 避免同一帧比较
                    iou = self._calculate_frame_iou(frame1, frame2)
                    max_iou = max(max_iou, iou)

        # 交并比大于0即满足条件
        return max_iou > 0.0

    def update(self, frame_idx, displacement_triggered, angle_triggered, current_frame_data=None):
        """
        更新窗口状态，返回联合计数事件或None

        新增参数:
            current_frame_data: 当前帧的完整检测数据，用于宽松条件判断
        """
        # 文档2的冷却期管理：冷却期仍记录数据但不计入联合计数
        if self.cooldown_counter > 0:
            self.cooldown_counter -= 1
            self.window_status = f"冷却中({self.cooldown_counter}帧)"
            self._update_window_stats()
            return None

        # 记录角度法触发状态
        if angle_triggered and not self.angle_triggered:
            self.angle_triggered = True
            self.angle_trigger_frame = frame_idx
            self.angle_trigger_window.clear()  # 清空之前的窗口数据

        # 记录当前帧的触发状态
        current_triggers = []
        relaxed_displacement_triggered = False

        # 检查宽松条件（仅在角度法触发后）
        if self.angle_triggered and current_frame_data is not None:
            relaxed_displacement_triggered = self._check_relaxed_condition(current_frame_data)

        # 使用宽松条件或原始位移法触发
        effective_displacement_triggered = displacement_triggered or relaxed_displacement_triggered

        if effective_displacement_triggered:
            current_triggers.append("displacement")
            if relaxed_displacement_triggered:
                current_triggers.append("displacement_relaxed")  # 标记为宽松触发
                self.relaxed_triggers += 1

        if angle_triggered:
            current_triggers.append("angle")

        # 添加到窗口
        window_event = {
            'frame': frame_idx,
            'triggers': current_triggers,
            'displacement_triggered': effective_displacement_triggered,
            'angle_triggered': angle_triggered,
            'relaxed_displacement_triggered': relaxed_displacement_triggered
        }
        self.trigger_window.append(window_event)

        # 更新窗口统计
        self._update_window_stats()

        # 文档2的宽松触发逻辑：只要窗口期内有两种触发即可
        has_displacement = any(event['displacement_triggered'] for event in self.trigger_window)
        has_angle = any(event['angle_triggered'] for event in self.trigger_window)

        # 宽松触发条件：窗口内同时有两种触发
        if has_displacement and has_angle:
            # 触发联合计数
            self.union_count += 1
            self.last_union_trigger_frame = frame_idx
            self.cooldown_counter = self.cooldown_frames

            # 记录触发事件
            trigger_info = {
                'frame': frame_idx,
                'union_count': self.union_count,
                'displacement_triggered': has_displacement,
                'angle_triggered': has_angle,
                'relaxed_triggered': any(event['relaxed_displacement_triggered'] for event in self.trigger_window),
                'window_size_at_trigger': len(self.trigger_window)
            }
            self.trigger_events.append(trigger_info)

            # 清空窗口和相关状态
            self.trigger_window.clear()
            self.angle_triggered = False  # 重置角度法触发状态
            self.angle_trigger_window.clear()
            self.window_status = "联合计数触发！"
            self._update_window_stats()

            union_event = {
                "frame": int(frame_idx),
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
                "count": int(self.union_count),
                "trigger_frame": int(frame_idx),
                "method": "union_based",
                "displacement_in_window": has_displacement,
                "angle_in_window": has_angle,
                "relaxed_trigger_used": relaxed_displacement_triggered,
                "window_size": len(self.trigger_window)
            }

            return union_event
        else:
            # 更新窗口状态
            status_parts = []
            if has_displacement:
                status_parts.append("位移法")
            if has_angle:
                status_parts.append("角度法")
            if relaxed_displacement_triggered:
                status_parts.append("宽松条件")

            if status_parts:
                self.window_status = f"已触发: {', '.join(status_parts)}"
            else:
                self.window_status = "等待触发"

            return None

    def _update_window_stats(self):
        """更新窗口统计信息"""
        self.displacement_triggers_in_window = sum(
            1 for event in self.trigger_window if event['displacement_triggered']
        )
        self.angle_triggers_in_window = sum(
            1 for event in self.trigger_window if event['angle_triggered']
        )
        self.window_fill_percent = len(self.trigger_window) / self.window_size * 100

    def get_visualization_data(self):
        """获取可视化数据"""
        return {
            'window_status': self.window_status,
            'window_fill_percent': self.window_fill_percent,
            'displacement_triggers': self.displacement_triggers_in_window,
            'angle_triggers': self.angle_triggers_in_window,
            'union_count': self.union_count,
            'cooldown_left': self.cooldown_counter,
            'window_size': self.window_size,
            'current_window_events': len(self.trigger_window),
            'last_union_trigger_frame': self.last_union_trigger_frame,
            'angle_triggered': self.angle_triggered,
            'relaxed_triggers': self.relaxed_triggers,
            'angle_trigger_window_size': len(self.angle_trigger_window)
        }


class UnionPoleCounter:
    def __init__(self, fps=25,
                 union_window_size=config['counting']['union_window_size'],
                 cooldown_frames=config['counting']['union_cooldown_frames']):
        """
        初始化优化的联合钻杆计数器 - 添加宽松条件支持
        """
        self.fps = fps
        self.union_window_size = union_window_size

        # 初始化优化的计数器
        self.displacement_counter = RobustPoleCounter(
            cooldown_frames=config['counting']['displacement']['cooldown_frames'],
            displacement_threshold=config['counting']['displacement']['displacement_threshold'],
            pole_conf_threshold=config['counting']['displacement']['pole_conf_threshold'],
            person_pole_conf_threshold=config['counting']['displacement']['person_pole_conf_threshold']
        )

        self.angle_counter = AngleBasedCounter(
            cooldown_frames=config['counting']['angle']['cooldown_frames'],
            angle_threshold=config['counting']['angle']['angle_threshold'],
            conf_threshold=config['counting']['angle']['conf_threshold']
        )

        # 初始化联合计数窗口（支持宽松条件）
        self.union_window = UnionCounterWindow(
            window_size=union_window_size,
            cooldown_frames=cooldown_frames
        )

        # 计数状态
        self.displacement_count = 0
        self.angle_count = 0
        self.union_count = 0
        self.final_count = 0

        # 当前帧数据
        self.current_frame_data = {}
        self.frame_index = 0

        # 触发历史
        self.trigger_history = []

        # 新增：记录触发帧数据的列表
        self.triggered_frames_data = []

        # 新增：冷却期状态跟踪
        self.in_cooldown = False
        self.last_trigger_frame = -999999

    def update(self, frame_idx, detections):
        self.frame_index = frame_idx

        # 检查是否在冷却期
        current_in_cooldown = (frame_idx - self.last_trigger_frame) < self.union_window.cooldown_frames

        # 如果从非冷却期进入冷却期，记录触发帧数据
        if not self.in_cooldown and current_in_cooldown and self.last_trigger_frame >= 0:
            # 记录触发帧数据
            self._record_trigger_frame_data(self.last_trigger_frame)

        self.in_cooldown = current_in_cooldown

        # 调用基础计数器
        result = self.displacement_counter.update(frame_idx, detections)
        if isinstance(result, tuple) and len(result) == 2:
            self.displacement_count, displacement_event = result
        else:
            self.displacement_count = result
            displacement_event = None

        angle_count_result = self.angle_counter.update(frame_idx, detections)
        self.angle_count = self.angle_counter.count

        # 检测触发事件
        disp_triggered = (displacement_event is not None)
        angle_triggered = (angle_count_result is not None)

        # 记录触发历史
        if disp_triggered or angle_triggered:
            trigger_info = {
                'frame': frame_idx,
                'displacement_triggered': disp_triggered,
                'angle_triggered': angle_triggered,
                'displacement_count': self.displacement_count,
                'angle_count': self.angle_count
            }
            self.trigger_history.append(trigger_info)

        # 更新当前帧数据（先更新，以便获取完整数据用于宽松条件判断）
        self._update_frame_data(frame_idx, detections, disp_triggered, angle_triggered, None)

        # 更新联合计数窗口（传递当前帧数据用于宽松条件判断）
        union_event = self.union_window.update(
            frame_idx,
            disp_triggered,
            angle_triggered,
            self.current_frame_data  # 传递当前帧数据用于宽松条件判断
        )

        # 更新联合计数和触发帧
        if union_event:
            self.union_count = union_event['count']
            self.last_trigger_frame = frame_idx
            self.final_count = self.union_count
        else:
            self.final_count = self.union_count

        return {
            'displacement_count': self.displacement_count,
            'angle_count': self.angle_count,
            'union_count': self.union_count,
            'final_count': self.final_count
        }

    # 其他方法保持不变...
    def _record_trigger_frame_data(self, trigger_frame):
        """记录触发帧的数据"""
        # 获取触发帧的完整数据
        trigger_data = {
            'frame': trigger_frame,
            'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),
            'displacement_count': self.displacement_count,
            'angle_count': self.angle_count,
            'union_count': self.union_count,
            'final_count': self.final_count,
            'trigger_type': 'union_count'
        }

        # 检查是否是宽松条件触发
        window_data = self.union_window.get_visualization_data()
        if window_data.get('relaxed_triggers', 0) > 0:
            trigger_data['trigger_type'] = 'union_count_relaxed'

        disp_trigger_data = self.displacement_counter.get_trigger_frame_data()
        if disp_trigger_data:
            trigger_data.update({
                'trigger_pole_x': disp_trigger_data.get('pole_x', 0),
                'trigger_pole_y': disp_trigger_data.get('pole_y', 0),
                'trigger_overlap': disp_trigger_data.get('overlap', 0),
                'trigger_displacement': disp_trigger_data.get('person_pole_displacement', 0)
            })

        self.triggered_frames_data.append(trigger_data)

    def _update_frame_data(self, frame_idx, detections, disp_trigger, angle_trigger, union_event):
        """更新帧数据，冷却期数据归零"""
        # 如果在冷却期，数据归零
        if self.in_cooldown:
            self.current_frame_data = {
                # 基础信息
                'frame': frame_idx,
                'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),

                # 坐标和角度信息归零
                'pole_x': 0,
                'pole_y': 0,
                'angle': 0,
                'person_pole_x': 0,
                'person_pole_y': 0,

                # 检测有效性归False
                'valid_pole': False,
                'valid_person_pole': False,

                # 重叠度和位移归零
                'overlap': 0,
                'person_pole_displacement': 0,

                # 角度法相关归零
                'angle_valid_detection': False,
                'angle_change': 0,

                # 计数信息保持不变（计数不清零）
                'pp_count': self.displacement_count,
                'angle_count': self.angle_count,
                'union_count': self.union_count,

                # 窗口状态显示冷却
                'window_status': f"冷却中({self.union_window.cooldown_frames - (frame_idx - self.last_trigger_frame)}帧)",
                'window_fill_percent': 0
            }
        else:
            # 非冷却期，正常记录数据
            disp_data = self.displacement_counter.get_detection_data()
            angle_data = self.angle_counter.get_angle_detection_data()
            window_data = self.union_window.get_visualization_data()
            raw_angle_data = self.angle_counter.get_raw_detection_data()
            disp_raw_data = self.displacement_counter.get_raw_detection_data()

            self.current_frame_data = {
                # 基础信息 (字段1-2)
                'frame': frame_idx,
                'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f"),

                # 坐标和角度信息 (字段3-7) - 使用原始数据确保对应
                'pole_x': raw_angle_data.get('pole_x', 0),
                'pole_y': raw_angle_data.get('pole_y', 0),
                'angle': raw_angle_data.get('pole_angle', 0),
                'person_pole_x': disp_raw_data.get('person_pole_x', 0),
                'person_pole_y': disp_raw_data.get('person_pole_y', 0),

                # 检测有效性 (字段8-9) - 使用原始数据确保对应
                'valid_pole': disp_data.get('valid_pole', False),
                'valid_person_pole': disp_data.get('valid_person_pole', False),

                # 重叠度和位移 (字段10-11) - 使用位移法计算数据
                'overlap': disp_data.get('overlap', 0),
                'person_pole_displacement': disp_data.get('person_pole_displacement', 0),

                # 角度法相关 (字段12-13)
                'angle_valid_detection': angle_data.get('angle_valid_detection', False),
                'angle_change': angle_data.get('angle_change', 0),

                # 计数信息 (字段14-16)
                'pp_count': self.displacement_count,
                'angle_count': self.angle_count,
                'union_count': self.union_count,

                # 窗口状态 (字段17-18)
                'window_status': window_data.get('window_status', '等待触发'),
                'window_fill_percent': window_data.get('window_fill_percent', 0)
            }

    def get_triggered_frames_data(self):
        """获取所有触发帧的数据（用于写入Excel）"""
        return self.triggered_frames_data.copy()

    def get_current_frame_data(self):
        """获取当前帧的完整数据"""
        return self.current_frame_data.copy()

    def get_counts(self):
        """获取各方法的计数结果"""
        return {
            'displacement_count': self.displacement_count,
            'angle_count': self.angle_count,
            'union_count': self.union_count,
            'final_count': self.final_count,
            'in_cooldown': self.in_cooldown,
            'cooldown_remaining': max(0, self.union_window.cooldown_frames - (
                    self.frame_index - self.last_trigger_frame)) if self.last_trigger_frame >= 0 else 0,
            'relaxed_triggers': self.union_window.relaxed_triggers
        }