import glob

import pandas as pd

from ultralytics import YOLO
import numpy as np
import cv2
from tools import *

CLASSES_OBB = ('pole','PowerHead_Drill','Dazzling','person_pole','person')


class OBBDetector():
    def __init__(self, modelpath=None):
        self.ptName=None
        if modelpath is None:
            # 获取weight目录下所有.pt文件
            model_files = self.find_pt_files("weight")

            if not model_files:
                raise FileNotFoundError("未在weight目录下找到任何.pt模型文件")

            # 优先选择最新修改的文件
            modelpath = self.get_latest_file(model_files)
            print(f"自动选择模型文件: {os.path.basename(modelpath)}")
            self.ptName=os.path.basename(modelpath)
        self.model = YOLO(modelpath)

    def find_pt_files(self, directory):
        """查找目录下所有.pt文件"""
        # 支持相对路径和绝对路径
        if not os.path.isabs(directory):
            directory = os.path.join(os.getcwd(), directory)

        # 确保目录存在
        if not os.path.exists(directory):
            raise FileNotFoundError(f"目录不存在: {directory}")

        # 获取所有.pt文件（不区分大小写）
        return glob.glob(os.path.join(directory, "*.pt"), recursive=True)

    def get_latest_file(self, file_list):
        """从文件列表中获取最新修改的文件"""
        return max(file_list, key=os.path.getmtime)

    def predict(self, img, conf_threshold=0.2):
        results = self.model(img, conf=conf_threshold, verbose=False)
        detections = []

        for result in results:
            if result.obb is not None:
                boxes = result.obb.xywhr.cpu().numpy()
                clss = result.obb.cls.cpu().numpy().astype(int)
                confs = result.obb.conf.cpu().numpy()

                for i, (box, cls_id, conf) in enumerate(zip(boxes, clss, confs)):
                    if box.shape[0] >= 5:
                        cx, cy, w, h, angle_rad = box[:5]
                        angle_deg = np.degrees(angle_rad) % 360

                        corners = cv2.boxPoints(
                            ((cx, cy), (w, h), angle_deg)
                        ).astype(int).tolist()

                        # 添加 xyxyxyxy 格式的坐标
                        xyxyxyxy = []
                        for point in corners:
                            xyxyxyxy.append(point[0])
                            xyxyxyxy.append(point[1])

                        detections.append({
                            'class': CLASSES_OBB[int(cls_id)],
                            'conf': float(conf),
                            'position': corners,
                            'xyxyxyxy': xyxyxyxy,  # 添加 xyxyxyxy 键
                            'angle': float(angle_deg),
                            'centerPoint': (float(cx), float(cy))
                        })
        return detections
    # def predict(self, img, conf_threshold=0.2):
    #     results = self.model(img, conf=conf_threshold, verbose=False)
    #     detections = []
    #
    #     for result in results:
    #         if result.obb is not None:
    #             boxes = result.obb.xywhr.cpu().numpy()
    #             clss = result.obb.cls.cpu().numpy().astype(int)
    #             confs = result.obb.conf.cpu().numpy()  # 新增置信度提取
    #
    #             for i, (box, cls_id, conf) in enumerate(zip(boxes, clss, confs)):
    #                 if box.shape[0] >= 5:
    #                     cx, cy, w, h, angle_rad = box[:5]
    #                     angle_deg = np.degrees(angle_rad) % 360
    #
    #                     # 关键修改：计算四个顶点坐标
    #                     corners = cv2.boxPoints(  # 使用OpenCV计算旋转矩形顶点
    #                         ((cx, cy), (w, h), angle_deg)
    #                     ).astype(int).tolist()
    #
    #                     detections.append({
    #                         'class': CLASSES_OBB[int(cls_id)],  # 直接使用循环变量
    #                         'conf': float(conf),  # 使用当前检测框的置信度
    #                         'position': corners,  # 格式：[[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
    #                         'angle': float(angle_deg),
    #                         'centerPoint': (float(cx), float(cy))
    #                     })
    #     # print(detections)
    #
    #     return detections

    # def drawbox(self, img, detections):
    #     """改进版：动态文本偏移+自适应背景"""
    #     try:
    #         # 加载字体和颜色配置
    #         font_path = "fonts/simhei.ttf"
    #         font_size = 20
    #         font = ImageFont.truetype(font_path, font_size)
    #         class_mapping = {"PowerHead_Drill": "PowerHead_Drill",'pole':'pole','Dazzling':'Dazzling','person_pole':'person_pole','person':'person'}
    #
    #         # 转换为PIL格式
    #         img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    #         draw = ImageDraw.Draw(img_pil)
    #
    #         if not isinstance(detections, list):
    #             detections = [detections]
    #
    #         for idx, detection in enumerate(detections):
    #             try:
    #                 position = detection['position']
    #                 angle = detection['angle']
    #                 center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
    #                 cls_cn = class_mapping.get(detection['class'], detection['class'])
    #                 # text = f"{cls_cn} {detection['conf']:.2f}"
    #                 text = f"{cls_cn}"
    #                 # color = hextobgr(tempColorconfig.LabelColor)
    #                 color = (255,0,0)
    #                 color_rgb = color[::-1]  # BGR转RGB
    #                 img_width, img_height = img_pil.size
    #
    #                 # 绘制检测框
    #                 points = [(x, y) for [x, y] in position]
    #                 draw.polygon(points, outline=color_rgb, width=2)
    #                 draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=(255, 0, 0))
    #                 # 计算文本原始尺寸
    #                 text_bbox = draw.textbbox((0, 0), text, font=font)
    #                 text_w = text_bbox[2] - text_bbox[0]
    #                 text_h = text_bbox[3] - text_bbox[1]
    #
    #                 # 创建文本层（包含背景）
    #                 text_layer = Image.new("RGBA", (text_w + 10, text_h + 6), (255, 255, 255, 0))
    #                 text_draw = ImageDraw.Draw(text_layer)
    #
    #                 # 绘制背景（圆角矩形）
    #                 bg_color = (255, 255, 220, 220)  # 浅黄色背景
    #                 text_draw.rounded_rectangle(
    #                     (0, 0, text_w + 10, text_h + 6),
    #                     radius=4,
    #                     fill=bg_color,
    #                     outline=(0, 0, 0, 128),
    #                     width=1
    #                 )
    #
    #                 # 绘制文本
    #                 text_draw.text((5, 3), text, font=font, fill=(0, 0, 0, 255))
    #
    #                 # 动态偏移计算（保持原偏移方向）
    #                 angle_rad = math.radians(angle)
    #                 offset_distance = 30  # 根据框体大小调整
    #                 dx = offset_distance * math.sin(angle_rad)
    #                 dy = -offset_distance * math.cos(angle_rad)
    #
    #                 # 调整旋转方向（关键修改点）
    #                 rotated_layer = text_layer.rotate(
    #                     angle,  # 改为正角度旋转
    #                     expand=True,
    #                     center=(text_layer.width / 2, text_layer.height / 2)
    #                 )
    #                 # 计算定位坐标（考虑旋转后的尺寸）
    #                 rot_w, rot_h = rotated_layer.size
    #                 text_x = int(center[0] + dx - rot_w / 2)
    #                 text_y = int(center[1] + dy - rot_h / 2)
    #                 # 边界保护
    #                 text_x = max(10, min(text_x, img_width - rot_w - 10))
    #                 text_y = max(10, min(text_y, img_height - rot_h - 10))
    #
    #                 # 合并到主图像
    #                 img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)
    #             except Exception as e:
    #                 print(f"第{idx}个检测绘制失败: {str(e)}")
    #                 continue
    #         return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
    #
    #     except Exception as e:
    #         print(f"全局绘图错误: {str(e)}")
    #         return img

    # def drawbox(self, img, detections):
    #     """改进版：修正旋转偏移问题"""
    #     try:
    #         font_path = "fonts/simhei.ttf"
    #         font_size = 20
    #         font = ImageFont.truetype(font_path, font_size)
    #         class_mapping = {"PowerHead_Drill": "PowerHead_Drill", 'pole': 'pole', 'Dazzling': 'Dazzling',
    #                          'person_pole': 'person_pole', 'person': 'person'}
    #
    #         img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    #         draw = ImageDraw.Draw(img_pil)
    #         img_width, img_height = img_pil.size
    #
    #         for idx, detection in enumerate(detections):
    #             try:
    #                 position = detection['position']
    #                 angle = detection['angle']
    #                 center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
    #                 cls_cn = class_mapping.get(detection['class'], detection['class'])
    #                 text = f"{cls_cn}"
    #
    #                 # 绘制检测框和中心点
    #                 points = [(x, y) for [x, y] in position]
    #                 draw.polygon(points, outline=(255, 0, 0), width=2)
    #                 draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=(255, 0, 0))
    #
    #                 # 文本层配置
    #                 text_bbox = draw.textbbox((0, 0), text, font=font)
    #                 text_w = text_bbox[2] - text_bbox[0]
    #                 text_h = text_bbox[3] - text_bbox[1]
    #
    #                 text_layer = Image.new("RGBA", (text_w + 20, text_h + 10), (255, 255, 255, 0))
    #                 text_draw = ImageDraw.Draw(text_layer)
    #
    #                 # 背景框（增加内边距）
    #                 text_draw.rounded_rectangle(
    #                     (0, 0, text_w + 20, text_h + 10),
    #                     radius=6,
    #                     fill=(255, 255, 220, 220),
    #                     outline=(0, 0, 0, 128),
    #                     width=1
    #                 )
    #                 text_draw.text((10, 5), text, font=font, fill=(0, 0, 0, 255))
    #
    #                 # 动态偏移计算（修正Y轴方向）
    #                 angle_rad = math.radians(angle)
    #                 offset_distance = 40  # 增大偏移量
    #                 dx = offset_distance * math.cos(angle_rad)  # 修改为cos在X轴
    #                 dy = offset_distance * math.sin(angle_rad)  # 修改为sin在Y轴
    #
    #                 # 旋转并计算位置
    #                 rotated_layer = text_layer.rotate(
    #                     -angle,  # 注意角度方向！OpenCV角度可能需要取反
    #                     expand=True,
    #                     center=(text_layer.width // 2, text_layer.height // 2),
    #                     resample=Image.BICUBIC
    #                 )
    #
    #                 # 锚点修正（确保旋转后中心对齐）
    #                 rot_w, rot_h = rotated_layer.size
    #                 text_x = int(center[0] + dx - rot_w // 2)
    #                 text_y = int(center[1] + dy - rot_h // 2)
    #
    #                 # 增强边界检查
    #                 text_x = max(10, min(text_x, img_width - rot_w - 10))
    #                 text_y = max(10, min(text_y, img_height - rot_h - 10))
    #
    #                 img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)
    #
    #             except Exception as e:
    #                 print(f"检测项{idx}绘制失败: {str(e)}")
    #                 continue
    #
    #         return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
    #
    #     except Exception as e:
    #         print(f"全局绘图错误: {str(e)}")
    #         return img
    #
    # def drawbox(self, img, detections, color=None):
    #     """改进版：修正旋转偏移问题，支持自定义颜色"""
    #     try:
    #         # 如果没有检测结果，直接返回原图
    #         if not detections:
    #             return img
    #
    #         font_path = "fonts/simhei.ttf"
    #         font_size = 20
    #         font = ImageFont.truetype(font_path, font_size)
    #         class_mapping = {"PowerHead_Drill": "PowerHead_Drill", 'pole': 'pole', 'Dazzling': 'Dazzling',
    #                          'person_pole': 'person_pole', 'person': 'person'}
    #
    #         # 设置默认颜色为红色 (BGR)
    #         if color is None:
    #             color = (255, 0, 0)  # 红色
    #
    #         # 将BGR转换为RGB
    #         rgb_color = (color[2], color[1], color[0])
    #
    #         # 将OpenCV图像转换为PIL图像
    #         img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    #         draw = ImageDraw.Draw(img_pil)
    #         img_width, img_height = img_pil.size
    #
    #         for idx, detection in enumerate(detections):
    #             try:
    #                 # 确保检测结果包含必要的键
    #                 if 'position' not in detection or 'centerPoint' not in detection:
    #                     logger.warning(f"检测结果 {idx} 缺少必要键")
    #                     continue
    #
    #                 position = detection['position']
    #                 center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
    #                 cls_cn = class_mapping.get(detection.get('class', 'unknown'), 'unknown')
    #                 text = f"{cls_cn}"
    #
    #                 # 获取角度（如果有）
    #                 angle = detection.get('angle', 0)
    #
    #                 # 绘制检测框和中心点 - 使用自定义颜色
    #                 points = [(x, y) for [x, y] in position]
    #                 draw.polygon(points, outline=rgb_color, width=2)
    #                 draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=rgb_color)
    #
    #                 # 文本层配置
    #                 text_bbox = draw.textbbox((0, 0), text, font=font)
    #                 text_w = text_bbox[2] - text_bbox[0]
    #                 text_h = text_bbox[3] - text_bbox[1]
    #
    #                 text_layer = Image.new("RGBA", (text_w + 20, text_h + 10), (255, 255, 255, 0))
    #                 text_draw = ImageDraw.Draw(text_layer)
    #
    #                 # 背景框
    #                 text_draw.rounded_rectangle(
    #                     (0, 0, text_w + 20, text_h + 10),
    #                     radius=6,
    #                     fill=(255, 255, 220, 220),
    #                     outline=(0, 0, 0, 128),
    #                     width=1
    #                 )
    #                 text_draw.text((10, 5), text, font=font, fill=(0, 0, 0, 255))
    #
    #                 # 动态偏移计算
    #                 angle_rad = math.radians(angle)
    #                 offset_distance = 40
    #                 dx = offset_distance * math.cos(angle_rad)
    #                 dy = offset_distance * math.sin(angle_rad)
    #
    #                 # 旋转文本层
    #                 rotated_layer = text_layer.rotate(
    #                     -angle,
    #                     expand=True,
    #                     center=(text_layer.width // 2, text_layer.height // 2),
    #                     resample=Image.BICUBIC
    #                 )
    #
    #                 # 计算文本位置
    #                 rot_w, rot_h = rotated_layer.size
    #                 text_x = int(center[0] + dx - rot_w // 2)
    #                 text_y = int(center[1] + dy - rot_h // 2)
    #
    #                 # 边界检查
    #                 text_x = max(10, min(text_x, img_width - rot_w - 10))
    #                 text_y = max(10, min(text_y, img_height - rot_h - 10))
    #
    #                 # 粘贴文本层
    #                 img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)
    #
    #             except Exception as e:
    #                 logger.error(f"检测项{idx}绘制失败: {str(e)}")
    #                 continue
    #
    #         # 将PIL图像转换回OpenCV格式
    #         return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
    #
    #     except Exception as e:
    #         logger.error(f"全局绘图错误: {str(e)}")
    #         return img

    # def drawbox(self, img, detections, color=None):
    #     """改进版：修正旋转偏移问题，支持自定义颜色，不同类别自动分配不同颜色"""
    #     try:
    #         # 如果没有检测结果，直接返回原图
    #         if not detections:
    #             return img
    #
    #         font_path = "fonts/simhei.ttf"
    #         font_size = 20
    #         font = ImageFont.truetype(font_path, font_size)
    #         class_mapping = {"PowerHead_Drill": "PowerHead_Drill", 'pole': 'pole', 'Dazzling': 'Dazzling',
    #                          'person_pole': 'person_pole', 'person': 'person'}
    #
    #         # 为不同类别预定义颜色列表（BGR格式）[1,3](@ref)
    #         class_colors = {
    #             "PowerHead_Drill": (255, 0, 0),  # 红色
    #             "pole": (0, 255, 0),  # 绿色
    #             "Dazzling": (0, 0, 255),  # 蓝色
    #             "person_pole": (255, 255, 0),  # 青色
    #             "person": (255, 0, 255),  # 紫色
    #             "unknown": (128, 128, 128)  # 灰色（未知类别）
    #         }
    #
    #         # 如果传入了自定义颜色，则覆盖默认颜色设置
    #         if color is None:
    #             # 使用类别特定颜色
    #             # 将OpenCV图像转换为PIL图像
    #             img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    #             draw = ImageDraw.Draw(img_pil)
    #             img_width, img_height = img_pil.size
    #
    #             for idx, detection in enumerate(detections):
    #                 try:
    #                     # 确保检测结果包含必要的键
    #                     if 'position' not in detection or 'centerPoint' not in detection:
    #                         logger.warning(f"检测结果 {idx} 缺少必要键")
    #                         continue
    #
    #                     position = detection['position']
    #                     center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
    #                     cls_cn = class_mapping.get(detection.get('class', 'unknown'), 'unknown')
    #                     text = f"{cls_cn}"
    #
    #                     # 获取角度（如果有）
    #                     angle = detection.get('angle', 0)
    #
    #                     # 根据类别获取颜色[1,3](@ref)
    #                     bgr_color = class_colors.get(cls_cn, class_colors["unknown"])  # 默认灰色
    #                     rgb_color = (bgr_color[2], bgr_color[1], bgr_color[0])  # BGR转RGB
    #
    #                     # 绘制检测框和中心点 - 使用类别特定颜色
    #                     points = [(x, y) for [x, y] in position]
    #                     draw.polygon(points, outline=rgb_color, width=2)
    #                     draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=rgb_color)
    #
    #                     # 文本层配置
    #                     text_bbox = draw.textbbox((0, 0), text, font=font)
    #                     text_w = text_bbox[2] - text_bbox[0]
    #                     text_h = text_bbox[3] - text_bbox[1]
    #
    #                     text_layer = Image.new("RGBA", (text_w + 20, text_h + 10), (255, 255, 255, 0))
    #                     text_draw = ImageDraw.Draw(text_layer)
    #
    #                     # 背景框 - 使用与检测框相同的颜色但半透明
    #                     base_color = rgb_color
    #                     bg_color = (base_color[0], base_color[1], base_color[2], 220)  # 添加透明度
    #                     outline_color = (base_color[0] // 2, base_color[1] // 2, base_color[2] // 2, 128)  # 深色边框
    #
    #                     text_draw.rounded_rectangle(
    #                         (0, 0, text_w + 20, text_h + 10),
    #                         radius=6,
    #                         fill=bg_color,
    #                         outline=outline_color,
    #                         width=1
    #                     )
    #                     text_draw.text((10, 5), text, font=font, fill=(0, 0, 0, 255))  # 黑色文字
    #
    #                     # 动态偏移计算
    #                     angle_rad = math.radians(angle)
    #                     offset_distance = 40
    #                     dx = offset_distance * math.cos(angle_rad)
    #                     dy = offset_distance * math.sin(angle_rad)
    #
    #                     # 旋转文本层
    #                     rotated_layer = text_layer.rotate(
    #                         -angle,
    #                         expand=True,
    #                         center=(text_layer.width // 2, text_layer.height // 2),
    #                         resample=Image.BICUBIC
    #                     )
    #
    #                     # 计算文本位置
    #                     rot_w, rot_h = rotated_layer.size
    #                     text_x = int(center[0] + dx - rot_w // 2)
    #                     text_y = int(center[1] + dy - rot_h // 2)
    #
    #                     # 边界检查
    #                     text_x = max(10, min(text_x, img_width - rot_w - 10))
    #                     text_y = max(10, min(text_y, img_height - rot_h - 10))
    #
    #                     # 粘贴文本层
    #                     img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)
    #
    #                 except Exception as e:
    #                     logger.error(f"检测项{idx}绘制失败: {str(e)}")
    #                     continue
    #
    #             # 将PIL图像转换回OpenCV格式
    #             return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
    #
    #     except Exception as e:
    #         logger.error(f"全局绘图错误: {str(e)}")
    #         return img


    # def drawbox(self, img, detections, color=None):
    #     """改进版：修正旋转偏移问题，支持自定义颜色，不同类别自动分配不同颜色，增加置信度过滤"""
    #     try:
    #         # 如果没有检测结果，直接返回原图
    #         if not detections:
    #             return img
    #
    #         font_path = "fonts/simhei.ttf"
    #         font_size = 20
    #         font = ImageFont.truetype(font_path, font_size)
    #         class_mapping = {"PowerHead_Drill": "PowerHead_Drill", 'pole': 'pole', 'Dazzling': 'Dazzling',
    #                          'person_pole': 'person_pole', 'person': 'person'}
    #
    #         # 置信度阈值配置
    #         confidence_thresholds = {
    #             "pole": 0.6,  # pole标签置信度 >= 0.6
    #             "person_pole": 0.3,  # person_pole标签置信度 >= 0.3
    #             # 其他类别默认不设阈值（设为0）
    #             "PowerHead_Drill": 0.0,
    #             "Dazzling": 0.0,
    #             "person": 0.0,
    #             "unknown": 0.0
    #         }
    #
    #         # 为不同类别预定义颜色列表（BGR格式）
    #         class_colors = {
    #             "PowerHead_Drill": (255, 0, 0),  # 红色
    #             "pole": (0, 255, 0),  # 绿色
    #             "Dazzling": (0, 0, 255),  # 蓝色
    #             "person_pole": (255, 255, 0),  # 青色
    #             "person": (255, 0, 255),  # 紫色
    #             "unknown": (128, 128, 128)  # 灰色（未知类别）
    #         }
    #
    #         # 如果传入了自定义颜色，则覆盖默认颜色设置
    #         if color is None:
    #             # 使用类别特定颜色
    #             # 将OpenCV图像转换为PIL图像
    #             img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    #             draw = ImageDraw.Draw(img_pil)
    #             img_width, img_height = img_pil.size
    #
    #             for idx, detection in enumerate(detections):
    #                 try:
    #                     # 确保检测结果包含必要的键
    #                     if 'position' not in detection or 'centerPoint' not in detection:
    #                         logger.warning(f"检测结果 {idx} 缺少必要键")
    #                         continue
    #
    #                     # 获取类别和置信度
    #                     cls_name = detection.get('class', 'unknown')
    #                     confidence = detection.get('conf', 0.0)  # 置信度键名可能是'conf'或'confidence'
    #
    #                     # 如果没有conf键，尝试使用confidence键
    #                     if confidence == 0.0 and 'confidence' in detection:
    #                         confidence = detection.get('confidence', 0.0)
    #
    #                     # 根据类别获取置信度阈值
    #                     threshold = confidence_thresholds.get(cls_name, 0.0)
    #
    #                     # 置信度过滤：如果置信度低于阈值，跳过绘制
    #                     if confidence < threshold:
    #                         continue
    #
    #                     position = detection['position']
    #                     center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
    #                     cls_cn = class_mapping.get(cls_name, 'unknown')
    #                     text = f"{cls_cn}"
    #
    #                     # 获取角度（如果有）
    #                     angle = detection.get('angle', 0)
    #
    #                     # 根据类别获取颜色
    #                     bgr_color = class_colors.get(cls_cn, class_colors["unknown"])  # 默认灰色
    #                     rgb_color = (bgr_color[2], bgr_color[1], bgr_color[0])  # BGR转RGB
    #
    #                     # 绘制检测框和中心点 - 使用类别特定颜色
    #                     points = [(x, y) for [x, y] in position]
    #                     draw.polygon(points, outline=rgb_color, width=2)
    #                     draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=rgb_color)
    #
    #                     # 文本层配置
    #                     text_bbox = draw.textbbox((0, 0), text, font=font)
    #                     text_w = text_bbox[2] - text_bbox[0]
    #                     text_h = text_bbox[3] - text_bbox[1]
    #
    #                     text_layer = Image.new("RGBA", (text_w + 20, text_h + 10), (255, 255, 255, 0))
    #                     text_draw = ImageDraw.Draw(text_layer)
    #
    #                     # 背景框 - 使用与检测框相同的颜色但半透明
    #                     base_color = rgb_color
    #                     bg_color = (base_color[0], base_color[1], base_color[2], 220)  # 添加透明度
    #                     outline_color = (base_color[0] // 2, base_color[1] // 2, base_color[2] // 2, 128)  # 深色边框
    #
    #                     text_draw.rounded_rectangle(
    #                         (0, 0, text_w + 20, text_h + 10),
    #                         radius=6,
    #                         fill=bg_color,
    #                         outline=outline_color,
    #                         width=1
    #                     )
    #
    #                     # 在文本中添加置信度信息（可选）
    #                     confidence_text = f"{cls_cn}({confidence:.2f})"
    #                     text_draw.text((10, 5), confidence_text, font=font, fill=(0, 0, 0, 255))  # 黑色文字
    #
    #                     # 动态偏移计算
    #                     angle_rad = math.radians(angle)
    #                     offset_distance = 40
    #                     dx = offset_distance * math.cos(angle_rad)
    #                     dy = offset_distance * math.sin(angle_rad)
    #
    #                     # 旋转文本层
    #                     rotated_layer = text_layer.rotate(
    #                         -angle,
    #                         expand=True,
    #                         center=(text_layer.width // 2, text_layer.height // 2),
    #                         resample=Image.BICUBIC
    #                     )
    #
    #                     # 计算文本位置
    #                     rot_w, rot_h = rotated_layer.size
    #                     text_x = int(center[0] + dx - rot_w // 2)
    #                     text_y = int(center[1] + dy - rot_h // 2)
    #
    #                     # 边界检查
    #                     text_x = max(10, min(text_x, img_width - rot_w - 10))
    #                     text_y = max(10, min(text_y, img_height - rot_h - 10))
    #
    #                     # 粘贴文本层
    #                     img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)
    #
    #                 except Exception as e:
    #                     logger.error(f"检测项{idx}绘制失败: {str(e)}")
    #                     continue
    #
    #             # 将PIL图像转换回OpenCV格式
    #             return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)
    #
    #     except Exception as e:
    #         logger.error(f"全局绘图错误: {str(e)}")
    #         return img

    def drawbox(self, img, detections, color=None):
        """改进版：修正旋转偏移问题，支持自定义颜色，不同类别自动分配不同颜色，增加置信度过滤"""
        try:
            # 如果没有检测结果，直接返回原图
            if not detections:
                return img

            font_path = "fonts/simhei.ttf"
            font_size = 20
            font = ImageFont.truetype(font_path, font_size)
            class_mapping = {"PowerHead_Drill": "PowerHead_Drill", 'pole': 'pole', 'Dazzling': 'Dazzling',
                             'person_pole': 'person_pole', 'person': 'person'}

            # 置信度阈值配置
            confidence_thresholds = {
                "pole": 0.3,  # pole标签置信度 >= 0.6
                "person_pole": 0.6,  # person_pole标签置信度 >= 0.3
                # 其他类别默认不设阈值（设为0）
                "PowerHead_Drill": 0.0,
                "Dazzling": 0.0,
                "person": 0.0,
                "unknown": 0.0
            }

            # 为不同类别预定义颜色列表（BGR格式）
            class_colors = {
                "PowerHead_Drill": (255, 0, 0),  # 红色
                "pole": (0, 255, 0),  # 绿色
                "Dazzling": (0, 0, 255),  # 蓝色
                "person_pole": (255, 255, 0),  # 青色
                "person": (255, 0, 255),  # 紫色
                "unknown": (128, 128, 128)  # 灰色（未知类别）
            }

            # 如果传入了自定义颜色，则覆盖默认颜色设置
            if color is None:
                # 使用类别特定颜色
                # 将OpenCV图像转换为PIL图像
                img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
                draw = ImageDraw.Draw(img_pil)
                img_width, img_height = img_pil.size

                for idx, detection in enumerate(detections):
                    try:
                        # 确保检测结果包含必要的键
                        if 'position' not in detection or 'centerPoint' not in detection:
                            logger.warning(f"检测结果 {idx} 缺少必要键")
                            continue

                        # 获取类别和置信度
                        cls_name = detection.get('class', 'unknown')
                        confidence = detection.get('conf', 0.0)  # 置信度键名可能是'conf'或'confidence'

                        # 如果没有conf键，尝试使用confidence键
                        if confidence == 0.0 and 'confidence' in detection:
                            confidence = detection.get('confidence', 0.0)

                        # 根据类别获取置信度阈值
                        threshold = confidence_thresholds.get(cls_name, 0.0)

                        # 置信度过滤：如果置信度低于阈值，跳过绘制
                        if confidence < threshold:
                            continue

                        position = detection['position']
                        center = (int(detection['centerPoint'][0]), int(detection['centerPoint'][1]))
                        cls_cn = class_mapping.get(cls_name, 'unknown')

                        # 修改点1：在文本中添加置信度信息，保留两位小数
                        confidence_text = f"{cls_cn}({confidence:.2f})"
                        text = confidence_text  # 使用包含置信度的文本

                        # 获取角度（如果有）
                        angle = detection.get('angle', 0)

                        # 根据类别获取颜色
                        bgr_color = class_colors.get(cls_cn, class_colors["unknown"])  # 默认灰色
                        rgb_color = (bgr_color[2], bgr_color[1], bgr_color[0])  # BGR转RGB

                        # 绘制检测框和中心点 - 使用类别特定颜色
                        points = [(x, y) for [x, y] in position]
                        draw.polygon(points, outline=rgb_color, width=2)
                        draw.ellipse([(center[0] - 3, center[1] - 3), (center[0] + 3, center[1] + 3)], fill=rgb_color)

                        # 文本层配置
                        text_bbox = draw.textbbox((0, 0), text, font=font)
                        text_w = text_bbox[2] - text_bbox[0]
                        text_h = text_bbox[3] - text_bbox[1]

                        text_layer = Image.new("RGBA", (text_w + 20, text_h + 10), (255, 255, 255, 0))
                        text_draw = ImageDraw.Draw(text_layer)

                        # 背景框 - 使用与检测框相同的颜色但半透明
                        base_color = rgb_color
                        bg_color = (base_color[0], base_color[1], base_color[2], 220)  # 添加透明度
                        outline_color = (base_color[0] // 2, base_color[1] // 2, base_color[2] // 2, 128)  # 深色边框

                        text_draw.rounded_rectangle(
                            (0, 0, text_w + 20, text_h + 10),
                            radius=6,
                            fill=bg_color,
                            outline=outline_color,
                            width=1
                        )

                        # 修改点2：使用包含置信度的文本
                        text_draw.text((10, 5), text, font=font, fill=(0, 0, 0, 255))  # 黑色文字

                        # 动态偏移计算
                        angle_rad = math.radians(angle)
                        offset_distance = 40
                        dx = offset_distance * math.cos(angle_rad)
                        dy = offset_distance * math.sin(angle_rad)

                        # 旋转文本层
                        rotated_layer = text_layer.rotate(
                            -angle,
                            expand=True,
                            center=(text_layer.width // 2, text_layer.height // 2),
                            resample=Image.BICUBIC
                        )

                        # 计算文本位置
                        rot_w, rot_h = rotated_layer.size
                        text_x = int(center[0] + dx - rot_w // 2)
                        text_y = int(center[1] + dy - rot_h // 2)

                        # 边界检查
                        text_x = max(10, min(text_x, img_width - rot_w - 10))
                        text_y = max(10, min(text_y, img_height - rot_h - 10))

                        # 粘贴文本层
                        img_pil.paste(rotated_layer, (text_x, text_y), rotated_layer)

                    except Exception as e:
                        logger.error(f"检测项{idx}绘制失败: {str(e)}")
                        continue

                # 将PIL图像转换回OpenCV格式
                return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)

        except Exception as e:
            logger.error(f"全局绘图错误: {str(e)}")
            return img





# if __name__ == '__main__':
#     model = OBBDetector()
#     img = cv2.imread(r"test2.png")
#     detections = model.predict(img)  # 获取检测结果
#     resimg = model.drawbox(img, detections)  # 绘制检测框
#     cv2.imshow("test", resimg)
#     cv2.waitKey(0)

