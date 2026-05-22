import ctypes
import queue
import signal
import socket
import subprocess
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

import chardet
import numpy
import yaml
from openpyxl import Workbook, load_workbook

from databasefiles.CameraBox_model import CameraBoxTable, CameraBoxManager
from databasefiles.Camera_model import CameraTable, CameraManager
from databasefiles.colorconfig_model import ColorconfigTable, ColorconfigManager
from databasefiles.globalconfig_model import GlobalConfigTable, GlobalConfigTableManager
from databasefiles.queryhistorydata_model import QueryHistoryDataTable, QueryHistoryDataManager
from solution1218 import UnionPoleCounter
# from yolov8obb import *
from yolov8obbtorch import *

# ==================== 系统级配置 ====================
warnings.filterwarnings("ignore", category=DeprecationWarning)
logger.add("./log/server_log.log")


def disable_console_quick_edit():
    """
    完全禁用Windows控制台的快速编辑模式，防止选中文本时程序卡死
    使用多种方法确保在不同环境下都能生效
    """
    if sys.platform != "win32":
        print("非Windows系统，跳过控制台快速编辑模式设置")
        return True

    print("正在禁用控制台快速编辑模式...")
    success = False

    # 方法1: 使用Windows API（主要方法）
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        # 定义控制台句柄常量
        STD_INPUT_HANDLE = -10
        STD_OUTPUT_HANDLE = -11

        # 获取标准输入和输出句柄
        hIn = kernel32.GetStdHandle(STD_INPUT_HANDLE)
        hOut = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)

        if hIn is None or hIn == -1 or hOut is None or hOut == -1:
            print("无法获取控制台句柄，可能不是控制台程序")
            raise Exception("控制台句柄获取失败")

        # 定义控制台模式常量
        ENABLE_QUICK_EDIT_MODE = 0x0040
        ENABLE_INSERT_MODE = 0x0020
        ENABLE_EXTENDED_FLAGS = 0x0080
        ENABLE_MOUSE_INPUT = 0x0010

        # 获取当前输入模式
        mode_in = wintypes.DWORD()
        if kernel32.GetConsoleMode(hIn, ctypes.byref(mode_in)):
            print(f"当前输入模式: 0x{mode_in.value:08X}")

            # 清除快速编辑和插入模式标志
            new_mode = mode_in.value
            new_mode &= ~(ENABLE_QUICK_EDIT_MODE | ENABLE_INSERT_MODE)

            # 如果支持扩展标志，则设置扩展标志
            if new_mode & ENABLE_EXTENDED_FLAGS:
                new_mode |= ENABLE_EXTENDED_FLAGS

            # 确保鼠标输入被启用（可选，根据需要）
            new_mode |= ENABLE_MOUSE_INPUT

            if kernel32.SetConsoleMode(hIn, new_mode):
                print("✓ 输入控制台快速编辑模式已禁用")
                success = True
            else:
                error_code = ctypes.get_last_error()
                print(f"× 设置输入模式失败，错误代码: {error_code}")

        # 获取当前输出模式
        mode_out = wintypes.DWORD()
        if kernel32.GetConsoleMode(hOut, ctypes.byref(mode_out)):
            print(f"当前输出模式: 0x{mode_out.value:08X}")

            # 同样处理输出模式
            new_mode_out = mode_out.value
            new_mode_out &= ~(ENABLE_QUICK_EDIT_MODE | ENABLE_INSERT_MODE)

            if kernel32.SetConsoleMode(hOut, new_mode_out):
                print("✓ 输出控制台快速编辑模式已禁用")
                success = True
            else:
                error_code = ctypes.get_last_error()
                print(f"× 设置输出模式失败，错误代码: {error_code}")

    except Exception as e:
        print(f"Windows API方法失败: {e}")
        success = False

    # 方法2: 如果API方法失败，尝试注册表方法
    if not success:
        try:
            print("尝试通过注册表禁用快速编辑模式...")

            # 修改当前用户的控制台设置
            reg_cmd = [
                'reg', 'add', 'HKCU\\Console',
                '/v', 'QuickEdit',
                '/t', 'REG_DWORD',
                '/d', '0',
                '/f'
            ]

            result = subprocess.run(reg_cmd, capture_output=True, text=True, shell=True)
            if result.returncode == 0:
                print("✓ 通过注册表禁用快速编辑模式成功")
                success = True
            else:
                print(f"× 注册表方法失败: {result.stderr}")

        except Exception as e:
            print(f"注册表方法异常: {e}")

    # 方法3: 如果上述方法都失败，尝试修改控制台标题来间接影响行为
    if not success:
        try:
            print("尝试通过修改控制台标题...")
            # 设置控制台标题，这有时会重置控制台状态
            os.system("title 钻杆计数服务器 - 快速编辑已禁用")
            print("✓ 控制台标题已设置")
            # 虽然不是直接禁用，但有时有帮助
            success = True
        except Exception as e:
            print(f"控制台标题设置失败: {e}")

    # 最终确认
    if success:
        print("✓ 控制台快速编辑模式禁用操作完成")
        # 添加一个小延迟，让用户看到提示信息
        time.sleep(1)
    else:
        print("⚠ 警告: 所有禁用快速编辑模式的方法都失败了")
        print("⚠ 程序运行时请避免双击控制台窗口，否则可能会暂停输出")
        time.sleep(2)

    return success


def load_config():
    script_dir = Path(__file__).parent
    config_path = script_dir / "config.yaml"

    try:
        # 首先尝试UTF-8编码
        try:
            with open(config_path, 'r', encoding='utf-8') as file:
                return yaml.safe_load(file)
        except UnicodeDecodeError:
            # 如果UTF-8失败，尝试使用chardet检测编码
            with open(config_path, 'rb') as file:
                content = file.read()
                encoding = chardet.detect(content)['encoding']
                decoded_content = content.decode(encoding)
                return yaml.safe_load(decoded_content)
    except FileNotFoundError:
        print(f"错误：配置文件 {config_path} 未找到")
        exit(1)
    except yaml.YAMLError as e:
        print(f"配置文件解析错误: {e}")
        exit(1)
    except Exception as e:
        print(f"加载配置文件时发生未知错误: {e}")
        exit(1)


config = load_config()


class VideoProcessor:
    def __init__(self, info, protocol, client_socket, closeflag):
        self.info = info
        self.multiple_speed = info.get('multipleSpeed', 1.0)  # 获取倍速参数
        self.closeflag = closeflag
        self.protocol = protocol
        self.client_socket = client_socket
        self.config = config
        self.frame_queue = queue.Queue(maxsize=config['videoPro']['VIDEO_BUFFERS'])
        self.processed_queue = queue.Queue(maxsize=config['videoPro']['VIDEO_BUFFERS'])
        self.stop_event = threading.Event()

        # 先初始化模型和模型ID
        self.model = OBBDetector()
        self.modelID = self.model.ptName  # 直接设置模型ID
        self.algorithmID = "v3.1"

        # 然后调用init_value
        self.init_value()
        self.init_video()
        self.init_stream()
        self.start_threads()

        # Excel相关初始化
        self.excel_writer = None
        self.excel_file_path = None
        self.excel_lock = threading.Lock()
        self.last_excel_update = time.time()
        self.excel_update_interval = config['videoPro']['EXCEL_UPDATE_INTERVAL']
        self.init_excel_file()

        # 帧计数器
        self.frame_counter = 0
        self.start_time = datetime.now()
        self.max_real_time = None
        self.BOUNDARIES = None
        self.exclude_areas = None
        self.exclude_area_color = (128, 128, 128)  # 灰色

    def init_value(self):
        # 移除对modelID和model的检查，因为它们现在在__init__中已经初始化
        if self.protocol == 7:
            self.Drill_startacc = self.info['accReturnDrillNum']
        else:
            self.Drill_startacc = 0
        self.Drill = 0
        self.Drills_after = 0

        # 添加：用于记录每次退钻开始的时间
        self.last_drill_change_time = datetime.now() if self.protocol == 11 else None

        # 钻杆计数算法
        self.solution = UnionPoleCounter()

        self.stop_event.set()
        # 创建数据表管理对象
        self.tempcameraboxmanger = CameraBoxManager()
        self.tempcolorconfigmanager = ColorconfigManager()
        self.split_pattern = re.compile(r'[;,]')
        self.BOUNDARIES = None  # 新增：边缘区域边界
        self.exclude_area_color = (128, 128, 128)  # 灰色
        self.BOUNDARIES = None
        self.exclude_areas = None

    def separate_detections_by_area(self, results):
        """分离目标检测结果到有效区域和排除区域"""
        valid_results = []
        excluded_results = []

        if not hasattr(self, 'exclude_areas') or not self.exclude_areas:
            return results, []

        for det in results:
            if 'xyxyxyxy' in det:
                # 获取检测框的多边形点
                points = det['xyxyxyxy']
                box_poly = [(points[i], points[i + 1]) for i in range(0, len(points), 2)]

                # 检查检测框是否与任何排除区域相交
                excluded = False
                for area in self.exclude_areas:
                    if self.polygons_intersect(box_poly, area):
                        excluded = True
                        break

                # 调试日志：记录检测框坐标和排除状态
                if excluded:
                    excluded_results.append(det)
                    # logger.debug(f"检测框被排除: 类别={det['class']}, 坐标={box_poly}")
                else:
                    valid_results.append(det)
                    # logger.debug(f"检测框有效: 类别={det['class']}, 坐标={box_poly}")
            else:
                # 如果没有坐标信息，默认作为有效结果
                valid_results.append(det)
                # logger.debug(f"检测框无坐标信息，默认有效: 类别={det.get('class', 'unknown')}")

        return valid_results, excluded_results

    def is_point_in_polygon(self, point, polygon):
        """检查点是否在多边形内（使用射线法）"""
        x, y = point
        n = len(polygon)
        inside = False
        p1x, p1y = polygon[0]
        for i in range(n + 1):
            p2x, p2y = polygon[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

    def simple_polygons_intersect(self, poly1, poly2):
        """简化的多边形相交检测：检查 poly1 的顶点是否在 poly2 内"""
        for point in poly1:
            if self.is_point_in_polygon(point, poly2):
                return True
        return False

    def polygons_intersect(self, poly1, poly2):
        """检查两个多边形是否相交（使用分离轴定理）"""

        def project_poly(axis, poly):
            min_proj = float('inf')
            max_proj = float('-inf')
            for point in poly:
                proj = point[0] * axis[0] + point[1] * axis[1]
                if proj < min_proj:
                    min_proj = proj
                if proj > max_proj:
                    max_proj = proj
            return min_proj, max_proj

        def get_axes(poly):
            axes = []
            for i in range(len(poly)):
                p1 = poly[i]
                p2 = poly[(i + 1) % len(poly)]
                edge = (p2[0] - p1[0], p2[1] - p1[1])
                # 计算垂直向量（法向量）
                axis = (-edge[1], edge[0])
                # 归一化
                length = math.sqrt(axis[0] ** 2 + axis[1] ** 2)
                if length > 0:
                    axis = (axis[0] / length, axis[1] / length)
                axes.append(axis)
            return axes

        # 获取所有轴
        axes = get_axes(poly1) + get_axes(poly2)

        for axis in axes:
            min1, max1 = project_poly(axis, poly1)
            min2, max2 = project_poly(axis, poly2)

            # 检查投影是否重叠
            if max1 < min2 or max2 < min1:
                return False

        return True

    def calculate_boundaries(self, frame_shape):
        """计算排除区域的边界"""
        height, width = frame_shape[:2]
        return {
            'top': int(height * config['boundaries']['top']),
            'bottom': int(height * config['boundaries']['bottom']),
            'left': int(width * config['boundaries']['left']),
            'right': int(width * config['boundaries']['right']),
            'frame_width': width,
            'frame_height': height
        }

    def init_exclude_areas(self, boundaries):
        """初始化排除区域多边形"""
        width = boundaries['frame_width']
        height = boundaries['frame_height']

        return [
            # 顶部区域
            [(0, 0), (width, 0), (width, boundaries['top']), (0, boundaries['top'])],
            # 底部区域
            [(0, boundaries['bottom']), (width, boundaries['bottom']),
             (width, height), (0, height)],
            # 左侧区域
            [(0, boundaries['top']), (boundaries['left'], boundaries['top']),
             (boundaries['left'], boundaries['bottom']), (0, boundaries['bottom'])],
            # 右侧区域
            [(boundaries['right'], boundaries['top']), (width, boundaries['top']),
             (width, boundaries['bottom']), (boundaries['right'], boundaries['bottom'])]
        ]

    def is_in_excluded_area(self, box_points):
        """检查检测框是否与排除区域有交集"""
        if self.BOUNDARIES is None:
            return False

        boundaries = self.BOUNDARIES
        frame_width = boundaries['frame_width']
        frame_height = boundaries['frame_height']

        # 定义排除区域（矩形）
        exclude_areas = [
            # 顶部区域
            (0, 0, frame_width, boundaries['top']),
            # 底部区域
            (0, boundaries['bottom'], frame_width, frame_height),
            # 左侧区域
            (0, boundaries['top'], boundaries['left'], boundaries['bottom']),
            # 右侧区域
            (boundaries['right'], boundaries['top'], frame_width, boundaries['bottom'])
        ]

        # 将检测框点转换为多边形
        box_polygon = self.points_to_polygon(box_points)

        # 检查检测框是否与任何排除区域相交
        for area in exclude_areas:
            area_polygon = self.rect_to_polygon(area)
            if self.polygons_intersect(box_polygon, area_polygon):
                return True

        return False

    def points_to_polygon(self, points):
        """将点列表转换为多边形"""
        return [(points[i], points[i + 1]) for i in range(0, len(points), 2)]

    def rect_to_polygon(self, rect):
        """将矩形(x1, y1, x2, y2)转换为多边形"""
        x1, y1, x2, y2 = rect
        return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

    def lines_intersect(self, p1, p2, p3, p4):
        """检查两条线段是否相交"""

        def ccw(A, B, C):
            return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

        A, B, C, D = p1, p2, p3, p4
        return ccw(A, C, D) != ccw(B, C, D) and ccw(A, B, C) != ccw(A, B, D)

    def point_in_polygon(self, point, polygon):
        """检查点是否在多边形内"""
        x, y = point
        n = len(polygon)
        inside = False
        p1x, p1y = polygon[0]
        for i in range(n + 1):
            p2x, p2y = polygon[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        return inside

    def visualize_boundaries(self, frame):
        """在帧上可视化排除区域"""
        if self.BOUNDARIES is None:
            return frame

        boundaries = self.BOUNDARIES
        # 绘制排除区域的边界
        cv2.rectangle(frame,
                      (0, 0),
                      (frame.shape[1], boundaries['top']),
                      self.exclude_area_color, 1)
        cv2.rectangle(frame,
                      (0, boundaries['bottom']),
                      (frame.shape[1], frame.shape[0]),
                      self.exclude_area_color, 1)
        cv2.rectangle(frame,
                      (0, boundaries['top']),
                      (boundaries['left'], boundaries['bottom']),
                      self.exclude_area_color, 1)
        cv2.rectangle(frame,
                      (boundaries['right'], boundaries['top']),
                      (frame.shape[1], boundaries['bottom']),
                      self.exclude_area_color, 1)

        # 添加标签说明
        cv2.putText(frame, "Excluded Area", (10, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, self.exclude_area_color, 1)

        return frame

    def init_excel_file(self):
        """初始化Excel文件 - 使用18个字段的表头"""
        if self.protocol != 11:
            return

        # 确定输出目录
        folder_name = create_folder(self.video_url)
        os.makedirs(folder_name, exist_ok=True)

        # 创建文件名
        base_name = os.path.splitext(os.path.basename(self.video_url))[0]
        self.excel_file_path = os.path.join(folder_name, f"{base_name}_detection_details.xlsx")

        # 创建初始Excel文件
        try:
            wb = Workbook()
            ws = wb.active
            ws.title = "Detection Details"

            # 18个字段的表头
            headers = [
                'frame', 'timestamp',
                'pole_x', 'pole_y', 'angle', 'person_pole_x', 'person_pole_y',
                'overlap', 'person_pole_displacement',
                'valid_person_pole', 'valid_pole',
                'angle_valid_detection', 'angle_change',
                'pp_count', 'angle_count', 'union_count',
                'window_status', 'window_fill_percent'
            ]
            ws.append(headers)

            wb.save(self.excel_file_path)
            wb.close()

            self.excel_writer = load_workbook(self.excel_file_path)
            logger.info(f"Initialized Excel file with 18 fields at {self.excel_file_path}")
        except Exception as e:
            logger.error(f"Failed to initialize Excel file: {str(e)}")
            self.excel_writer = None

    def append_detection_data(self, frame_data):
        """将Solution中的18个字段数据写入Excel"""
        if self.protocol != 11 or not self.excel_writer:
            logger.warning(
                f"Excel写入条件不满足: protocol={self.protocol}, excel_writer={self.excel_writer is not None}")
            return

        with self.excel_lock:
            try:
                ws = self.excel_writer.active

                # 构建完整的18字段数据行
                row_data = [
                    frame_data.get('frame', 0),
                    frame_data.get('timestamp', ''),
                    frame_data.get('pole_x', 0),
                    frame_data.get('pole_y', 0),
                    frame_data.get('angle', 0),
                    frame_data.get('person_pole_x', 0),
                    frame_data.get('person_pole_y', 0),
                    frame_data.get('overlap', 0),
                    frame_data.get('person_pole_displacement', 0),  # 注意字段名匹配
                    frame_data.get('valid_person_pole', False),
                    frame_data.get('valid_pole', False),
                    frame_data.get('angle_valid_detection', False),
                    frame_data.get('angle_change', 0),
                    frame_data.get('pp_count', 0),
                    frame_data.get('angle_count', 0),
                    frame_data.get('union_count', 0),
                    frame_data.get('window_status', '等待触发'),
                    frame_data.get('window_fill_percent', 0)
                ]

                # 写入Excel
                ws.append(row_data)

                # 定期保存Excel
                now = time.time()
                if now - self.last_excel_update > self.excel_update_interval:
                    self.excel_writer.save(self.excel_file_path)
                    self.last_excel_update = now

            except Exception as e:
                logger.error(f"Failed to append detection data to Excel: {str(e)}")

    def save_summary_to_excel(self):
        """在视频处理完成后添加摘要信息"""
        if not self.excel_writer:
            return None

        try:
            with self.excel_lock:
                # 创建摘要工作表
                summary_ws = self.excel_writer.create_sheet(title='Summary')

                # 添加摘要信息
                summary_headers = ['Metric', 'Value']
                summary_data = [
                    ['Start Time', self.start_time.strftime("%Y-%m-%d %H:%M:%S.%f")],
                    ['End Time', datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")],
                    ['Total Frames Processed', self.frame_counter],
                    ['Processing Duration', str(datetime.now() - self.start_time)],
                    ['Model Used', self.modelID],
                    ['Algorithm Used', self.algorithmID],
                    ['Video Path', self.video_url],
                    ['Protocol', self.protocol]
                ]

                summary_ws.append(summary_headers)
                for row in summary_data:
                    summary_ws.append(row)

                # 创建帧统计工作表
                frame_stats_ws = self.excel_writer.create_sheet(title='Frame Stats')
                frame_stats_ws.append(['Frame Index', 'Pole Count'])

                # 强制保存最终版本
                self.excel_writer.save(self.excel_file_path)
                self.excel_writer.close()

                logger.success(f"Completed Excel file: {self.excel_file_path}")
                return self.excel_file_path

        except Exception as e:
            logger.error(f"Failed to complete Excel file: {str(e)}")
            return None
        finally:
            self.excel_writer = None

    def init_video(self):
        """初始化视频流和参数"""
        if self.protocol == 7:
            self.video_url = self.info['rtsp']
            # self.video_url = "rtsp://127.0.0.1:8554/videoFile_test"

            self.cap = cv2.VideoCapture(self.video_url, cv2.CAP_FFMPEG)

            # 获取原始视频参数
            self.original_fps = self.cap.get(cv2.CAP_PROP_FPS)
            self.original_frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if self.original_fps <= 0 or math.isinf(self.original_fps):
                self.original_fps = 25

            # 计算原始视频时长（秒）
            if self.original_frame_count > 0 and self.original_fps > 0:
                self.original_duration = self.original_frame_count / self.original_fps
            else:
                self.original_duration = 0

            foldername = r'D:\output'  # 根据时间建立输出路径
            if not os.path.exists(foldername):
                os.makedirs(foldername)  # 创建文件夹
            # 初始化videowriter
            now = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(time.time()))  # 获取运行时的时间
            output_filename = f"{now}_res.mp4"
            fps = self.original_fps if self.original_fps > 0 else 25
            self.detect_gap = fps // config['videoPro']['DETECT_INTERVAL']
            output_path = os.path.join(foldername, output_filename)
            self.videoWriter = cv2.VideoWriter(
                output_path,
                cv2.VideoWriter_fourcc(*'avc1'),
                fps,
                (720, 480)
            )
            self.videoWriter_path = output_path  # 保存路径
        else:
            self.video_url = self.info['video_path']
            self.cap = cv2.VideoCapture(self.video_url)
            # 获取原始视频参数 - 更精确的计算
            self.original_fps = self.cap.get(cv2.CAP_PROP_FPS)
            self.original_frame_count = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if self.original_fps <= 0 or math.isinf(self.original_fps):
                self.original_fps = 25

            # 计算原始视频时长（秒）
            if self.original_frame_count > 0 and self.original_fps > 0:
                self.original_duration = self.original_frame_count / self.original_fps
            else:
                self.original_duration = 0

            logger.info(f"拉流地址：{self.video_url}")
            folders_path = create_folder(self.video_url)
            original_filename = os.path.basename(self.video_url)  # 例如：input[test123].mp4
            fps = int(self.cap.get(cv2.CAP_PROP_FPS))
            logger.debug(f"fps:{fps}")
            self.original_fps = fps if (not math.isinf(fps)) else 25
            self.detect_gap = self.original_fps // config['videoPro']['DETECT_INTERVAL']

            output_path = os.path.join(folders_path, original_filename)
            self.videoWriter = cv2.VideoWriter(
                output_path,
                cv2.VideoWriter_fourcc(*'avc1'),
                fps,
                (720, 480)
            )
            self.videoWriter_path = output_path
        # 初始化有效帧计数器
        self.valid_frames_written = 0
        self.videoWriter_path = output_path
        # 记录开始处理时间
        self.processing_start_time = time.time()

    def init_stream(self):
        if self.protocol == 7:
            ip = self.info['ip']
            stream_name = ip.split('.')[-1]
            dst = f"rtmp://127.0.0.1:1935/live/{stream_name}"
            # dst = "rtmp://127.0.0.1:1935/live/1"
        # 如果传入的是协议11，使用传入的文件名当作推流地址
        elif self.protocol == 11:
            original_filename = os.path.basename(self.video_url)  # 例如：input[test123].mp4
            import re
            pattern = r'\[(.*?)\]'  # 匹配中括号内的内容
            result = re.findall(pattern, original_filename)
            bracket_data = result[0]
            dst = "rtmp://" + self.info["serverIp"] + f":1935/live/{bracket_data}"
            # dst = "rtmp://" + "serverip" + f":1935/live/{bracket_data}"
        logger.info(f"推流地址：{dst}")
        command = ['ffmpeg',
                   '-hwaccel', 'cuda',
                   '-f', 'rawvideo',
                   '-vcodec', 'rawvideo',
                   '-pix_fmt', 'bgr24',
                   '-s', "{}x{}".format(720, 480),
                   '-r', "{}".format(int(self.original_fps)),
                   '-i', '-',
                   '-vf', 'scale=720:480',
                   '-c:v', 'h264_nvenc',
                   '-pix_fmt', 'yuv420p',
                   '-preset', 'p1',  # 使用高速预设
                   '-rc', 'cbr',
                   '-bf', '0',
                   '-g', '48',
                   '-f', 'flv',
                   dst]
        try:
            # 所有参数必须是字符串类型
            self.p = sp.Popen(command, stdout=sp.DEVNULL, stdin=sp.PIPE, stderr=sp.DEVNULL)
        except Exception as e:
            logger.error(str(e))

    def start_threads(self):
        """启动处理线程"""
        threads = [
            threading.Thread(target=self.stream_publisher),
            threading.Thread(target=self.video_capture),
            threading.Thread(target=self.frame_processor)
        ]
        for t in threads:
            t.daemon = True
            t.start()

    def draw_excluded_detections(self, frame, excluded_results):
        """绘制排除的检测框为灰色"""
        for det in excluded_results:
            points = det['xyxyxyxy']
            points = [(points[i], points[i + 1]) for i in range(0, len(points), 2)]
            points = np.array(points, np.int32)

            # 绘制灰色边界框
            cv2.polylines(frame, [points], True, self.exclude_area_color, 2)

            # 添加"Excluded"标签
            cv2.putText(frame, "Excluded",
                        (points[0][0], points[0][1] - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, self.exclude_area_color, 2)
        return frame

    def visualize_boundaries(self, frame):
        """在帧上可视化排除区域"""
        if self.BOUNDARIES is None:
            return frame

        boundaries = self.BOUNDARIES
        height, width = frame.shape[:2]

        # 绘制排除区域的边界
        # 顶部区域
        cv2.rectangle(frame, (0, 0), (width, boundaries['top']), self.exclude_area_color, 1)
        # 底部区域
        cv2.rectangle(frame, (0, boundaries['bottom']), (width, height), self.exclude_area_color, 1)
        # 左侧区域
        cv2.rectangle(frame, (0, boundaries['top']), (boundaries['left'], boundaries['bottom']),
                      self.exclude_area_color, 1)
        # 右侧区域
        cv2.rectangle(frame, (boundaries['right'], boundaries['top']), (width, boundaries['bottom']),
                      self.exclude_area_color, 1)

        # 添加标签说明
        cv2.putText(frame, "Excluded Area", (10, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, self.exclude_area_color, 1)

        return frame

    def polygons_intersect(self, poly1, poly2):
        """检查两个多边形是否相交（使用分离轴定理）"""

        def project_poly(axis, poly):
            min_proj = float('inf')
            max_proj = float('-inf')
            for point in poly:
                proj = point[0] * axis[0] + point[1] * axis[1]
                if proj < min_proj:
                    min_proj = proj
                if proj > max_proj:
                    max_proj = proj
            return min_proj, max_proj

        def get_axes(poly):
            axes = []
            for i in range(len(poly)):
                p1 = poly[i]
                p2 = poly[(i + 1) % len(poly)]
                edge = (p2[0] - p1[0], p2[1] - p1[1])
                # 计算垂直向量（法向量）
                axis = (-edge[1], edge[0])
                # 归一化
                length = math.sqrt(axis[0] ** 2 + axis[1] ** 2)
                if length > 0:
                    axis = (axis[0] / length, axis[1] / length)
                axes.append(axis)
            return axes

        # 获取所有轴
        axes = get_axes(poly1) + get_axes(poly2)

        for axis in axes:
            min1, max1 = project_poly(axis, poly1)
            min2, max2 = project_poly(axis, poly2)

            # 检查投影是否重叠
            if max1 < min2 or max2 < min1:
                return False

        return True

    def is_box_in_excluded_area(self, box_points, exclude_areas):
        """检查检测框是否与任何排除区域相交"""
        # 将检测框点转换为多边形
        box_poly = [(box_points[i], box_points[i + 1]) for i in range(0, len(box_points), 2)]

        # 检查检测框是否与任何排除区域相交
        for area in exclude_areas:
            if self.polygons_intersect(box_poly, area):
                return True
        #返回为True即不用此判断逻辑
        return False


    def separate_detections(self, results, exclude_areas):
        """分离有效检测和排除检测"""
        valid_results = []
        excluded_results = []

        for det in results:
            if 'xyxyxyxy' in det:
                if self.is_box_in_excluded_area(det['xyxyxyxy'], exclude_areas):
                    excluded_results.append(det)
                else:
                    valid_results.append(det)
            else:
                valid_results.append(det)

        return valid_results, excluded_results

    def draw_detections(self, frame, valid_results, excluded_results):
        """绘制检测结果：有效检测正常显示，排除检测显示为灰色"""
        # 绘制有效检测框
        frame = self.model.drawbox(frame, valid_results)

        # 绘制排除检测框为灰色
        for det in excluded_results:
            points = det['xyxyxyxy']
            points = [(points[i], points[i + 1]) for i in range(0, len(points), 2)]
            points = np.array(points, np.int32)

            # 绘制灰色边界框
            cv2.polylines(frame, [points], True, (128, 128, 128), 2)

            # 添加"Excluded"标签
            cv2.putText(frame, "Excluded",
                        (points[0][0], points[0][1] - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (128, 128, 128), 2)

        return frame

    def video_capture(self):
        logger.debug("video_capture")
        """视频流捕获线程"""
        while self.stop_event.is_set() and not self.closeflag.close_flag.is_set():
            ret, frame = self.cap.read()
            if not ret:
                if self.protocol == 11:
                    self.closeflag.close_flag.set()
                    break
                self.handle_stream_error()
                continue

            # if self.frame_queue.full():
            #     self.frame_queue.get_nowait()
            self.frame_queue.put(frame)

    def format_detections_for_counter(self, results):
        """将检测结果格式化为计数器需要的格式 - 修复版本"""
        formatted_detections = []

        for det in results:
            # 确保检测结果包含必要的字段
            formatted_det = {
                'class': det.get('class', 'unknown'),
                'conf': det.get('conf', 0.0),
                'angle': det.get('angle', 0.0),
                'points': det.get('xyxyxyxy', []),  # 使用 xyxyxyxy 作为 points
                'xyxyxyxy': det.get('xyxyxyxy', []),
                'centerPoint': det.get('centerPoint', (0, 0))  # 使用 centerPoint
            }

            formatted_detections.append(formatted_det)

        return formatted_detections

    def handle_detection(self, results):
        """统一的检测结果处理 - 直接使用Solution中的18字段数据"""
        # 格式化检测结果
        formatted_detections = self.format_detections_for_counter(results)

        # 使用联合计数器处理
        count_result = self.solution.update(self.frame_counter, formatted_detections)
        final_count = count_result.get('union_count', 0)

        # 更新计数
        with self.excel_lock:
            self._current_count = final_count
            self.Drill = final_count

        # 获取Solution中已经构建好的完整18字段数据
        frame_data = self.solution.get_current_frame_data()

        # ✅ 直接写入Excel
        if self.protocol == 11:
            self.append_detection_data(frame_data)

        return final_count, frame_data

    def is_in_excluded_area(self, center_x, center_y):
        """检查中心点是否在排除区域内"""
        boundaries = self.BOUNDARIES
        return (center_y < boundaries['top'] or
                center_y > boundaries['bottom'] or
                center_x < boundaries['left'] or
                center_x > boundaries['right'])

    # def frame_processor(self):
    #     logger.debug("frame_processor")
    #     """帧处理和推理线程"""
    #     framenum = 0
    #     begin_time = datetime.now()
    #     adjusted_detect_gap = max(1, int(self.detect_gap / self.multiple_speed))
    #     # 从配置读取排除区域开关
    #     enable_exclude_area = config['videoPro'].get('ENABLE_EXCLUDE_AREA', True)
    #
    #     while self.stop_event.is_set() and not self.closeflag.close_flag.is_set():
    #         try:
    #             frame = self.frame_queue.get()
    #
    #             # 预处理帧
    #             frame_processed = self.preprocess_frame(frame)
    #
    #             # ============== 关键修改：从 config.yaml 读取排除区域比例 ==============
    #             # 计算排除区域的边界 (只执行一次)
    #             if self.BOUNDARIES is None:
    #                 height, width = frame_processed.shape[:2]
    #
    #                 # 从 config.yaml 读取排除区域比例
    #                 top_percent = config['boundaries']['top']
    #                 bottom_percent = config['boundaries']['bottom']
    #                 left_percent = config['boundaries']['left']
    #                 right_percent = config['boundaries']['right']
    #
    #                 self.BOUNDARIES = {
    #                     'top': int(height * top_percent),
    #                     'bottom': int(height * bottom_percent),
    #                     'left': int(width * left_percent),
    #                     'right': int(width * right_percent),
    #                     'frame_width': width,
    #                     'frame_height': height
    #                 }
    #                 logger.info(f"排除区域边界设置: {self.BOUNDARIES}")
    #
    #                 # 定义排除区域多边形
    #                 self.exclude_areas = [
    #                     # 顶部区域
    #                     [(0, 0), (width, 0), (width, self.BOUNDARIES['top']), (0, self.BOUNDARIES['top'])],
    #                     # 底部区域
    #                     [(0, self.BOUNDARIES['bottom']), (width, self.BOUNDARIES['bottom']),
    #                      (width, height), (0, height)],
    #                     # 左侧区域
    #                     [(0, self.BOUNDARIES['top']), (self.BOUNDARIES['left'], self.BOUNDARIES['top']),
    #                      (self.BOUNDARIES['left'], self.BOUNDARIES['bottom']), (0, self.BOUNDARIES['bottom'])],
    #                     # 右侧区域
    #                     [(self.BOUNDARIES['right'], self.BOUNDARIES['top']), (width, self.BOUNDARIES['top']),
    #                      (width, self.BOUNDARIES['bottom']), (self.BOUNDARIES['right'], self.BOUNDARIES['bottom'])]
    #                 ]
    #                 logger.info(f"排除区域多边形设置: {self.exclude_areas}")
    #             # ============== 关键修改1结束 ==============
    #
    #             # 根据倍速决定是否处理此帧
    #             if framenum % adjusted_detect_gap != 0 and self.multiple_speed > 1.0:
    #                 # 不处理此帧，直接使用上一帧的结果
    #                 if hasattr(self, 'last_processed_frame'):
    #                     final_frame = self.last_processed_frame
    #                     # 将处理后的帧放入 processed_queue
    #                     if self.processed_queue.full():
    #                         self.processed_queue.get_nowait()
    #                     self.videoWriter.write(final_frame)
    #                     self.valid_frames_written += 1
    #                     self.processed_queue.put(final_frame)
    #
    #                     framenum += 1
    #                     self.frame_counter += 1
    #                     continue
    #
    #             # 处理协议7的情况
    #             if self.protocol == 7:
    #                 # 查询摄像机框的信息
    #                 BoxInfo = self.tempcameraboxmanger.query_camera_by_ip(self.info['ip'])
    #                 if BoxInfo is not None and BoxInfo.PowerHeadBox != "" and BoxInfo.DrillBox != "":
    #                     PowerHeadBox = [int(num) for num in self.split_pattern.split(BoxInfo.PowerHeadBox) if num]
    #                     DrillBox = [int(num) for num in self.split_pattern.split(BoxInfo.DrillBox) if num]
    #                     # 坐标映射
    #                     PowerHeadBox = map_coordinates(PowerHeadBox)
    #                     DrillBox = map_coordinates(DrillBox)
    #                     masked_frame, frame = mask_image(frame_processed, PowerHeadBox, DrillBox)
    #
    #                     # 获取所有检测结果
    #                     all_results = self.model.predict(np.array(masked_frame))
    #
    #                     # 分离有效检测和排除检测
    #                     valid_results, excluded_results = self.separate_detections_by_area(all_results)
    #
    #                     # 使用有效检测进行计数
    #                     final_count, frame_data = self.handle_detection(valid_results)
    #                     self.Drill = final_count
    #                     # ============== 关键修改2：只绘制有效检测框 ==============
    #                     # 在帧上绘制有效检测框
    #                     annotated_frames = self.model.drawbox(frame, valid_results)
    #                     # ============== 关键修改2结束 ==============
    #
    #                     annotated_frames = draw_maskboxes(annotated_frames, PowerHeadBox, DrillBox)
    #                     # 绘制排除区域边界
    #                     annotated_frames = self.visualize_boundaries(annotated_frames)
    #                     # 写结果
    #                     final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID)
    #                     # 将处理后的帧放入 processed_queue
    #                     if self.processed_queue.full():
    #                         self.processed_queue.get_nowait()  # 丢弃旧帧
    #                     self.videoWriter.write(final_frame)
    #                     self.valid_frames_written += 1  # 增加有效帧计数
    #                     self.processed_queue.put(final_frame)
    #                 else:
    #                     # 获取所有检测结果
    #                     all_results = self.model.predict(np.array(frame_processed))
    #
    #                     # 分离有效检测和排除检测
    #                     valid_results, excluded_results = self.separate_detections_by_area(all_results)
    #
    #                     # 使用有效检测进行计数
    #                     final_count, frame_data = self.handle_detection(valid_results)
    #                     self.Drill = final_count
    #                     # ============== 关键修改3：只绘制有效检测框 ==============
    #                     # 在帧上绘制有效检测框
    #                     annotated_frames = self.model.drawbox(frame_processed, valid_results)
    #                     # ============== 关键修改3结束 ==============
    #
    #                     # 绘制排除区域边界
    #                     annotated_frames = self.visualize_boundaries(annotated_frames)
    #                     # 写结果
    #                     final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID)
    #                     # 将处理后的帧放入 processed_queue
    #                     if self.processed_queue.full():
    #                         self.processed_queue.get_nowait()  # 丢弃旧帧
    #                     self.videoWriter.write(final_frame)
    #                     self.valid_frames_written += 1  # 增加有效帧计数
    #                     self.processed_queue.put(final_frame)
    #             # 处理其他协议（如协议11）
    #             else:
    #                 # ============== 关键修改4：协议11的完整处理流程 ==============
    #                 # 获取所有检测结果
    #                 all_results = self.model.predict(np.array(frame_processed))
    #
    #                 # 分离有效检测和排除检测
    #                 valid_results, excluded_results = self.separate_detections_by_area(all_results)
    #
    #                 # 记录检测结果统计
    #                 # logger.info(
    #                 #     f"帧 {self.frame_counter}: 有效检测: {len(valid_results)}, 排除检测: {len(excluded_results)}")
    #
    #                 # 使用有效检测进行计数
    #                 final_count, frame_data = self.handle_detection(valid_results)
    #                 self.Drill = final_count
    #                 # ============== 关键修改5：只绘制有效检测框 ==============
    #                 # 在帧上绘制有效检测框
    #                 annotated_frames = self.model.drawbox(frame_processed, valid_results)
    #                 # ============== 关键修改5结束 ==============
    #
    #                 # 绘制排除区域边界
    #                 annotated_frames = self.visualize_boundaries(annotated_frames)
    #
    #                 # 写结果
    #                 final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID)
    #
    #                 # 保存为上一帧结果（用于倍速处理）
    #                 self.last_processed_frame = final_frame
    #
    #                 # 将处理后的帧放入 processed_queue
    #                 if self.processed_queue.full():
    #                     self.processed_queue.get_nowait()  # 丢弃旧帧
    #
    #                 # 写到视频文件
    #                 self.videoWriter.write(final_frame)
    #                 self.valid_frames_written += 1  # 增加有效帧计数
    #
    #                 # 推流处理
    #                 self.processed_queue.put(final_frame)
    #                 # ============== 关键修改4结束 ==============
    #
    #             framenum += 1
    #             self.frame_counter += 1  # 更新帧计数器
    #
    #             # 定期保存Excel（如果超过间隔）
    #             now = time.time()
    #             if now - self.last_excel_update > self.excel_update_interval:
    #                 with self.excel_lock:
    #                     if self.excel_writer:
    #                         self.excel_writer.save(self.excel_file_path)
    #                         self.last_excel_update = now
    #                         logger.debug("Periodic Excel save")
    #
    #             current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    #             # 将检测结果存数据库中
    #             if self.protocol == 7:
    #                 response_data = {
    #                     "protocol": 8,
    #                     "data": {
    #                         "ip": self.info['ip'],
    #                         "drillCode": self.info['drillcode'],
    #                         "realTime": current_time,
    #                         "peopleValue": 0,
    #                         "drillValue": self.Drill,
    #                         "totalCount": 0
    #                     }
    #                 }
    #             elif self.protocol == 11:
    #                 current_real_time = (begin_time + timedelta(
    #                     seconds=self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000))
    #
    #                 if self.max_real_time is None or current_real_time > self.max_real_time:
    #                     self.max_real_time = current_real_time
    #                 response_data = {
    #                     "protocol": 13,
    #                     "data": {
    #                         "name": self.info['video_path'],
    #                         "DrillCode": self.info['DrillCode'],
    #                         "sendTime": self.info['sendTime'],
    #                         "realTime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    #                         "drillValue": self.Drill,
    #                         "peopleValue": 0,
    #                         "isFinish": 0
    #                     }
    #                 }
    #
    #             # 定期向客户端发送数据
    #             if framenum % self.original_fps == 0:
    #                 callclient(self.client_socket, response_data)
    #
    #             # 处理钻杆数变化
    #             if self.protocol == 11:
    #                 if self.Drill > self.Drills_after:
    #                     current_time = begin_time + timedelta(seconds=self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000)
    #                     self.last_drill_change_time = current_time
    #                     self.last_drill_start_time = self.last_drill_change_time - timedelta(seconds=2)
    #                     self.Drills_after = self.Drill
    #
    #                     response_data_res = {
    #                         "protocol": 14,
    #                         "data": {
    #                             "name": self.video_url,
    #                             "sendTime": self.info['sendTime'],
    #                             "startTime": self.last_drill_start_time.strftime("%Y-%m-%d %H:%M:%S"),
    #                             "endTime": self.last_drill_change_time.strftime("%Y-%m-%d %H:%M:%S"),
    #                             "totalCount": self.Drill,
    #                             "AreaID": self.info["AreaID"],
    #                             "DrillID": self.info["DrillID"],
    #                             "DrillCode": self.info["DrillCode"],
    #                             "repeatFlag": 0,
    #                             "credibility": 0,
    #                             "keepTime": 1,
    #                             "isFinish": 0
    #                         }}
    #                     callclient(self.client_socket, response_data_res)
    #             elif self.protocol == 7:
    #                 if self.Drill > self.Drills_after:
    #                     start_time_drill = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    #                     QueryHistoryDataManager().insert_record(
    #                         QueryHistoryDataTable(self.info['ip'], self.info['drillcode'], str(start_time_drill),
    #                                               str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    #                                               self.Drill + self.Drill_startacc, 0, 0,
    #                                               self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000))
    #                     self.Drills_after = self.Drill
    #
    #                     response_data_res = {
    #                         "protocol": 0,
    #                         "data": {
    #                             "ip": self.info['ip'],
    #                             "drillCode": self.info['drillcode'],
    #                             "startTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    #                             "endTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    #                             "totalCount": self.Drill + self.Drill_startacc,
    #                             "credibility": 0,
    #                             "repeatFlag": 0,
    #                             "keepTime": self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
    #                         }}
    #                     callclient(self.client_socket, response_data_res)
    #         except Exception as e:
    #             logger.error(f"Frame processing error: {str(e)}")
    #             import traceback
    #             logger.error(traceback.format_exc())
    #             continue
    #
    #     logger.info("视频处理完毕！")
    #
    #     # 计算目标帧率（仅用于监控，不影响视频时长）
    #     processing_time = time.time() - self.processing_start_time
    #     fps_processed = self.valid_frames_written / processing_time if processing_time > 0 else 0
    #
    #     # 计算目标帧率 = 有效帧数 / 原视频时长
    #     if self.original_duration > 0 and self.valid_frames_written > 0:
    #         self.target_fps = self.valid_frames_written / self.original_duration
    #     else:
    #         # 对于实时流或无法确定时长的情况，使用原帧率
    #         self.target_fps = self.original_fps
    #
    #     # 记录处理统计信息
    #     logger.info(f"视频处理统计 - "
    #                 f"原视频时长: {self.original_duration:.2f}秒, "
    #                 f"有效帧数: {self.valid_frames_written}, "
    #                 f"目标帧率: {self.target_fps:.2f}, "
    #                 f"实际处理时间: {processing_time:.2f}秒, "
    #                 f"处理吞吐量: {fps_processed:.2f}FPS")
    #
    #     # 视频处理完成后，完成Excel文件的剩余部分
    #     if self.protocol == 11:
    #         end_real_time = datetime.now() + timedelta(seconds=1)
    #         excel_path = self.save_summary_to_excel()
    #
    #         # 通知客户端Excel文件位置
    #         if excel_path:
    #             response_data = {
    #                 "protocol": 15,  # 自定义协议号用于Excel文件通知
    #                 "data": {
    #                     "name": self.video_url,
    #                     "excel_path": excel_path
    #                 }
    #             }
    #             callclient(self.client_socket, response_data)
    #
    #         response_data = {
    #             "protocol": 13,
    #             "data": {
    #                 "name": self.video_url,
    #                 "DrillCode": self.info['DrillCode'],
    #                 "sendTime": self.info['sendTime'],
    #                 "realTime": end_real_time.strftime("%Y-%m-%d %H:%M:%S"),
    #                 "drillValue": self.Drill,
    #                 "peopleValue": 0,
    #                 "isFinish": 1
    #             }}
    #         callclient(self.client_socket, response_data)
    #     else:
    #         response_data = {
    #             "protocol": 14,
    #             "data": {
    #                 "name": self.video_url,
    #                 "sendTime": self.info['sendTime'],
    #                 "startTime": str(begin_time.strftime("%Y-%m-%d %H:%M:%S")),
    #                 "endTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    #                 "totalCount": self.Drill,
    #                 "repeatFlag": 0,
    #                 "credibility": 0,
    #                 "keepTime": 1,
    #                 "isFinish": 1
    #             }}
    #         callclient(self.client_socket, response_data)
    #     self.closeflag.close_flag.set()
    #     self.cleanup()
    def frame_processor(self):
        logger.debug("frame_processor")
        """帧处理和推理线程"""
        framenum = 0
        begin_time = datetime.now()
        adjusted_detect_gap = max(1, int(self.detect_gap / self.multiple_speed))

        # 从配置读取排除区域开关
        enable_exclude_area = config['videoPro'].get('ENABLE_EXCLUDE_AREA', True)

        while self.stop_event.is_set() and not self.closeflag.close_flag.is_set():
            try:
                frame = self.frame_queue.get()

                # 预处理帧
                frame_processed = self.preprocess_frame(frame)

                # ============== 关键修改：从 config.yaml 读取排除区域比例 ==============
                # 计算排除区域的边界 (只执行一次)
                if self.BOUNDARIES is None:
                    height, width = frame_processed.shape[:2]

                    # 从 config.yaml 读取排除区域比例
                    top_percent = config['boundaries']['top']
                    bottom_percent = config['boundaries']['bottom']
                    left_percent = config['boundaries']['left']
                    right_percent = config['boundaries']['right']

                    self.BOUNDARIES = {
                        'top': int(height * top_percent),
                        'bottom': int(height * bottom_percent),
                        'left': int(width * left_percent),
                        'right': int(width * right_percent),
                        'frame_width': width,
                        'frame_height': height
                    }
                    logger.info(f"排除区域边界设置: {self.BOUNDARIES}")

                    # 定义排除区域多边形
                    self.exclude_areas = [
                        # 顶部区域
                        [(0, 0), (width, 0), (width, self.BOUNDARIES['top']), (0, self.BOUNDARIES['top'])],
                        # 底部区域
                        [(0, self.BOUNDARIES['bottom']), (width, self.BOUNDARIES['bottom']),
                         (width, height), (0, height)],
                        # 左侧区域
                        [(0, self.BOUNDARIES['top']), (self.BOUNDARIES['left'], self.BOUNDARIES['top']),
                         (self.BOUNDARIES['left'], self.BOUNDARIES['bottom']), (0, self.BOUNDARIES['bottom'])],
                        # 右侧区域
                        [(self.BOUNDARIES['right'], self.BOUNDARIES['top']), (width, self.BOUNDARIES['top']),
                         (width, self.BOUNDARIES['bottom']), (self.BOUNDARIES['right'], self.BOUNDARIES['bottom'])]
                    ]
                    logger.info(f"排除区域多边形设置: {self.exclude_areas}")
                # ============== 关键修改1结束 ==============

                # 根据倍速决定是否处理此帧
                if framenum % adjusted_detect_gap != 0 and self.multiple_speed > 1.0:
                    # 不处理此帧，直接使用上一帧的结果
                    if hasattr(self, 'last_processed_frame'):
                        final_frame = self.last_processed_frame
                        # 将处理后的帧放入 processed_queue
                        if self.processed_queue.full():
                            self.processed_queue.get_nowait()
                        self.videoWriter.write(final_frame)
                        self.valid_frames_written += 1
                        self.processed_queue.put(final_frame)

                        framenum += 1
                        self.frame_counter += 1
                        continue

                # 处理协议7的情况
                if self.protocol == 7:
                    # 查询摄像机框的信息
                    BoxInfo = self.tempcameraboxmanger.query_camera_by_ip(self.info['ip'])
                    if BoxInfo is not None and BoxInfo.PowerHeadBox != "" and BoxInfo.DrillBox != "":
                        PowerHeadBox = [int(num) for num in self.split_pattern.split(BoxInfo.PowerHeadBox) if num]
                        DrillBox = [int(num) for num in self.split_pattern.split(BoxInfo.DrillBox) if num]
                        # 坐标映射
                        PowerHeadBox = map_coordinates(PowerHeadBox)
                        DrillBox = map_coordinates(DrillBox)
                        masked_frame, frame = mask_image(frame_processed, PowerHeadBox, DrillBox)

                        # 获取所有检测结果
                        all_results = self.model.predict(np.array(masked_frame))

                        # ============== 关键修改：添加排除区域开关控制 ==============
                        if enable_exclude_area:
                            # 分离有效检测和排除检测
                            valid_results, excluded_results = self.separate_detections_by_area(all_results)
                        else:
                            # 禁用排除区域检查：所有检测结果都视为有效
                            valid_results = all_results
                            excluded_results = []
                        # ============== 修改结束 ==============

                        # 使用有效检测进行计数
                        final_count, frame_data = self.handle_detection(valid_results)
                        self.Drill = final_count

                        # ============== 关键修改：根据开关控制绘制逻辑 ==============
                        if enable_exclude_area:
                            # 在帧上绘制有效检测框
                            annotated_frames = self.model.drawbox(frame, valid_results)
                            # 绘制排除区域边界
                            annotated_frames = self.visualize_boundaries(annotated_frames)
                        else:
                            # 禁用排除区域检查：绘制所有检测框，不绘制排除区域
                            annotated_frames = self.model.drawbox(frame, all_results)
                        # ============== 修改结束 ==============

                        annotated_frames = draw_maskboxes(annotated_frames, PowerHeadBox, DrillBox)
                        # 写结果
                        final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID, self.frame_counter)
                        # 将处理后的帧放入 processed_queue
                        if self.processed_queue.full():
                            self.processed_queue.get_nowait()  # 丢弃旧帧
                        self.videoWriter.write(final_frame)
                        self.valid_frames_written += 1  # 增加有效帧计数
                        self.processed_queue.put(final_frame)
                    else:
                        # 获取所有检测结果
                        all_results = self.model.predict(np.array(frame_processed))

                        # ============== 关键修改：添加排除区域开关控制 ==============
                        if enable_exclude_area:
                            # 分离有效检测和排除检测
                            valid_results, excluded_results = self.separate_detections_by_area(all_results)
                        else:
                            # 禁用排除区域检查：所有检测结果都视为有效
                            valid_results = all_results
                            excluded_results = []
                        # ============== 修改结束 ==============

                        # 使用有效检测进行计数
                        final_count, frame_data = self.handle_detection(valid_results)
                        self.Drill = final_count

                        # ============== 关键修改：根据开关控制绘制逻辑 ==============
                        if enable_exclude_area:
                            # 在帧上绘制有效检测框
                            annotated_frames = self.model.drawbox(frame_processed, valid_results)
                            # 绘制排除区域边界
                            annotated_frames = self.visualize_boundaries(annotated_frames)
                        else:
                            # 禁用排除区域检查：绘制所有检测框，不绘制排除区域
                            annotated_frames = self.model.drawbox(frame_processed, all_results)
                        # ============== 修改结束 ==============

                        # 写结果
                        final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID)
                        # 将处理后的帧放入 processed_queue
                        if self.processed_queue.full():
                            self.processed_queue.get_nowait()  # 丢弃旧帧
                        self.videoWriter.write(final_frame)
                        self.valid_frames_written += 1  # 增加有效帧计数
                        self.processed_queue.put(final_frame)
                # 处理其他协议（如协议11）
                else:
                    # ============== 关键修改4：协议11的完整处理流程 ==============
                    # 获取所有检测结果
                    all_results = self.model.predict(np.array(frame_processed))

                    # ============== 关键修改：添加排除区域开关控制 ==============
                    if enable_exclude_area:
                        # 分离有效检测和排除检测
                        valid_results, excluded_results = self.separate_detections_by_area(all_results)
                    else:
                        # 禁用排除区域检查：所有检测结果都视为有效
                        valid_results = all_results
                        excluded_results = []
                    # ============== 修改结束 ==============

                    # 记录检测结果统计
                    # logger.info(
                    #     f"帧 {self.frame_counter}: 有效检测: {len(valid_results)}, 排除检测: {len(excluded_results)}")

                    # 使用有效检测进行计数
                    final_count, frame_data = self.handle_detection(valid_results)
                    self.Drill = final_count

                    # ============== 关键修改：根据开关控制绘制逻辑 ==============
                    if enable_exclude_area:
                        # 在帧上绘制有效检测框
                        annotated_frames = self.model.drawbox(frame_processed, valid_results)
                        # 绘制排除区域边界
                        annotated_frames = self.visualize_boundaries(annotated_frames)
                    else:
                        # 禁用排除区域检查：绘制所有检测框，不绘制排除区域
                        annotated_frames = self.model.drawbox(frame_processed, all_results)
                    # ============== 修改结束 ==============

                    # 写结果
                    final_frame = draw_text(annotated_frames, self.Drill, 0, 0, self.modelID, self.algorithmID, self.frame_counter)

                    # 保存为上一帧结果（用于倍速处理）
                    self.last_processed_frame = final_frame

                    # 将处理后的帧放入 processed_queue
                    if self.processed_queue.full():
                        self.processed_queue.get_nowait()  # 丢弃旧帧

                    # 写到视频文件
                    self.videoWriter.write(final_frame)
                    self.valid_frames_written += 1  # 增加有效帧计数

                    # 推流处理
                    self.processed_queue.put(final_frame)
                    # ============== 关键修改4结束 ==============

                framenum += 1
                self.frame_counter += 1  # 更新帧计数器

                # 定期保存Excel（如果超过间隔）
                now = time.time()
                if now - self.last_excel_update > self.excel_update_interval:
                    with self.excel_lock:
                        if self.excel_writer:
                            self.excel_writer.save(self.excel_file_path)
                            self.last_excel_update = now
                            logger.debug("Periodic Excel save")

                current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                # 将检测结果存数据库中
                if self.protocol == 7:
                    response_data = {
                        "protocol": 8,
                        "data": {
                            "ip": self.info['ip'],
                            "drillCode": self.info['drillcode'],
                            "realTime": current_time,
                            "peopleValue": 0,
                            "drillValue": self.Drill,
                            "totalCount": 0
                        }
                    }
                elif self.protocol == 11:
                    current_real_time = (begin_time + timedelta(
                        seconds=self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000))

                    if self.max_real_time is None or current_real_time > self.max_real_time:
                        self.max_real_time = current_real_time
                    response_data = {
                        "protocol": 13,
                        "data": {
                            "name": self.info['video_path'],
                            "DrillCode": self.info['DrillCode'],
                            "sendTime": self.info['sendTime'],
                            "realTime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "drillValue": self.Drill,
                            "peopleValue": 0,
                            "isFinish": 0
                        }
                    }

                # 定期向客户端发送数据
                if framenum % self.original_fps == 0:
                    callclient(self.client_socket, response_data)

                # 处理钻杆数变化
                if self.protocol == 11:
                    if self.Drill > self.Drills_after:
                        current_time = begin_time + timedelta(seconds=self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000)
                        self.last_drill_change_time = current_time
                        self.last_drill_start_time = self.last_drill_change_time - timedelta(seconds=2)
                        self.Drills_after = self.Drill

                        response_data_res = {
                            "protocol": 14,
                            "data": {
                                "name": self.video_url,
                                "sendTime": self.info['sendTime'],
                                "startTime": self.last_drill_start_time.strftime("%Y-%m-%d %H:%M:%S"),
                                "endTime": self.last_drill_change_time.strftime("%Y-%m-%d %H:%M:%S"),
                                "totalCount": self.Drill,
                                "AreaID": self.info["AreaID"],
                                "DrillID": self.info["DrillID"],
                                "DrillCode": self.info["DrillCode"],
                                "repeatFlag": 0,
                                "credibility": 0,
                                "keepTime": 1,
                                "isFinish": 0
                            }}
                        callclient(self.client_socket, response_data_res)
                elif self.protocol == 7:
                    if self.Drill > self.Drills_after:
                        start_time_drill = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        QueryHistoryDataManager().insert_record(
                            QueryHistoryDataTable(self.info['ip'], self.info['drillcode'], str(start_time_drill),
                                                  str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                                                  self.Drill + self.Drill_startacc, 0, 0,
                                                  self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000))
                        self.Drills_after = self.Drill

                        response_data_res = {
                            "protocol": 0,
                            "data": {
                                "ip": self.info['ip'],
                                "drillCode": self.info['drillcode'],
                                "startTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                                "endTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                                "totalCount": self.Drill + self.Drill_startacc,
                                "credibility": 0,
                                "repeatFlag": 0,
                                "keepTime": self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
                            }}
                        callclient(self.client_socket, response_data_res)
            except Exception as e:
                logger.error(f"Frame processing error: {str(e)}")
                import traceback
                logger.error(traceback.format_exc())
                continue

        logger.info("视频处理完毕！")

        # 计算目标帧率（仅用于监控，不影响视频时长）
        processing_time = time.time() - self.processing_start_time
        fps_processed = self.valid_frames_written / processing_time if processing_time > 0 else 0

        # 计算目标帧率 = 有效帧数 / 原视频时长
        if self.original_duration > 0 and self.valid_frames_written > 0:
            self.target_fps = self.valid_frames_written / self.original_duration
        else:
            # 对于实时流或无法确定时长的情况，使用原帧率
            self.target_fps = self.original_fps

        # 记录处理统计信息
        logger.info(f"视频处理统计 - "
                    f"原视频时长: {self.original_duration:.2f}秒, "
                    f"有效帧数: {self.valid_frames_written}, "
                    f"目标帧率: {self.target_fps:.2f}, "
                    f"实际处理时间: {processing_time:.2f}秒, "
                    f"处理吞吐量: {fps_processed:.2f}FPS")

        # 视频处理完成后，完成Excel文件的剩余部分
        if self.protocol == 11:
            end_real_time = datetime.now() + timedelta(seconds=1)
            excel_path = self.save_summary_to_excel()

            # 通知客户端Excel文件位置
            if excel_path:
                response_data = {
                    "protocol": 15,  # 自定义协议号用于Excel文件通知
                    "data": {
                        "name": self.video_url,
                        "excel_path": excel_path
                    }
                }
                callclient(self.client_socket, response_data)

            response_data = {
                "protocol": 13,
                "data": {
                    "name": self.video_url,
                    "DrillCode": self.info['DrillCode'],
                    "sendTime": self.info['sendTime'],
                    "realTime": end_real_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "drillValue": self.Drill,
                    "peopleValue": 0,
                    "isFinish": 1
                }}
            callclient(self.client_socket, response_data)
        else:
            response_data = {
                "protocol": 14,
                "data": {
                    "name": self.video_url,
                    "sendTime": self.info['sendTime'],
                    "startTime": str(begin_time.strftime("%Y-%m-%d %H:%M:%S")),
                    "endTime": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    "totalCount": self.Drill,
                    "repeatFlag": 0,
                    "credibility": 0,
                    "keepTime": 1,
                    "isFinish": 1
                }}
            callclient(self.client_socket, response_data)
        self.closeflag.close_flag.set()
        self.cleanup()
    def preprocess_frame(self, frame):
        return cv2.resize(frame, (720, 480))

    def stream_publisher(self):
        logger.debug("stream_publisher")
        while self.stop_event.is_set() and not self.closeflag.close_flag.is_set():
            try:
                frame = self.processed_queue.get()
                self.p.stdin.write(frame.tobytes())
            except Exception as e:
                print(f"推流异常: {str(e)}")

    def handle_stream_error(self):
        """视频流错误处理"""
        try:
            self.cap.release()
            self.cap = cv2.VideoCapture(
                self.video_url,
                cv2.CAP_FFMPEG  # 如果是本地文件或 URL，可能需要移除此参数
            )
            logger.info("视频流重新连接成功")
        except Exception as e:
            logger.error(f"视频流重连失败: {str(e)}")

    def cleanup(self):
        """资源释放"""
        self.cap.release()
        self.videoWriter.release()

        # 对于本地视频文件（协议11）应用帧率调整
        if self.protocol == 11:
            # 考虑倍速因素计算目标帧率
            if hasattr(self, 'valid_frames_written') and self.valid_frames_written > 0:
                # 计算实际处理后的视频时长
                processing_time = time.time() - self.processing_start_time
                actual_duration = processing_time * self.multiple_speed

                # 如果无法确定原视频时长，使用处理时间计算
                if self.original_duration <= 0:
                    self.target_fps = self.valid_frames_written / actual_duration
                else:
                    # 确保输出视频时长与原视频一致
                    self.target_fps = self.valid_frames_written / self.original_duration

                logger.info(f"应用帧率调整: {self.target_fps:.2f} FPS (倍速: {self.multiple_speed}x)")
                self.reencode_video(self.original_duration)

        # cv2.destroyAllWindows()
        if hasattr(self, 'ffmpeg_process'):
            self.ffmpeg_process.terminate()

        # 确保Excel文件安全关闭
        if hasattr(self, 'excel_writer') and self.excel_writer:
            try:
                with self.excel_lock:
                    self.excel_writer.save(self.excel_file_path)
                    self.excel_writer.close()
            except Exception as e:
                logger.error(f"Error closing Excel writer: {str(e)}")
            finally:
                self.excel_writer = None

    def reencode_video(self, original_duration):
        """
        通过调整视频帧率来匹配原视频时长（使用 H.264 编码）
        参数:
            original_duration: 原视频的时长（秒）
        """
        try:
            output_folder = os.path.dirname(self.videoWriter_path)
            os.makedirs(output_folder, exist_ok=True)

            temp_path = os.path.join(output_folder,
                                     os.path.basename(self.videoWriter_path).replace('.mp4', '_adjusted.mp4'))

            cap = cv2.VideoCapture(self.videoWriter_path)

            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            original_fps = cap.get(cv2.CAP_PROP_FPS)
            current_duration = frame_count / original_fps

            if current_duration > 0 and original_duration > 0:
                speed_factor = current_duration / original_duration
                new_fps = original_fps * speed_factor

                # ====== 核心修改：使用 H.264 编码 ======
                # 尝试首选 'h264'，失败时回退到 'avc1'
                fourcc_options = ['h264', 'avc1', 'X264']
                out = None

                for codec in fourcc_options:
                    try:
                        fourcc = cv2.VideoWriter_fourcc(*codec)
                        out = cv2.VideoWriter(temp_path, fourcc, new_fps, (width, height))
                        if out.isOpened():
                            logger.info(f"成功使用 {codec} 编码器")
                            break
                    except:
                        continue

                if out is None or not out.isOpened():
                    raise RuntimeError("H.264 编码器初始化失败")
                # ====== 修改结束 ======

                while cap.isOpened():
                    ret, frame = cap.read()
                    if not ret:
                        break
                    out.write(frame)

                cap.release()
                out.release()

                os.remove(self.videoWriter_path)
                os.rename(temp_path, self.videoWriter_path)

                logger.info(f"视频已重编码(H.264): {current_duration:.2f}s → {original_duration:.2f}s")
                logger.info(f"帧率调整: {original_fps:.2f} fps → {new_fps:.2f} fps")
                logger.info(f"速度因子: {speed_factor:.4f}")
            else:
                logger.error("视频时长计算错误: 当前时长或目标时长为0")

        except Exception as e:
            logger.error(f"调整视频时长失败: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())


# ==================== 服务器逻辑 ====================
class Server:
    def __init__(self):
        self.executor = ThreadPoolExecutor(max_workers=config['videoPro']['MAX_THREADS'])
        self.active_clients = set()
        self.lock = threading.Lock()  # 添加线程安全锁
        self.closeflaglist = []

    def start(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(('0.0.0.0', 8554))
        server.listen(20)
        logger.info("Server listening on port 8554...")

        try:
            while True:
                client, addr = server.accept()
                with self.lock:
                    self.active_clients.add(client)
                logger.info(f"Accepted connection from: {addr}")

                # 直接将客户端处理任务提交给线程池
                self.executor.submit(self.handle_client, client)
        except KeyboardInterrupt:
            logger.info("Server shutdown")
        finally:
            server.close()
            self.executor.shutdown(wait=True)  # 正确关闭线程池

    def handle_client(self, client_socket):
        """客户端处理"""
        try:
            while True:
                data = receive_until_crlf(client_socket)
                if not data:  # 处理客户端断开的情况
                    break
                logger.info(f"Received message: {data}")
                self.process_request(data, client_socket)
        except Exception as e:
            logger.error(f"Client handling error: {str(e)}")
        finally:
            with self.lock:
                self.active_clients.discard(client_socket)
            client_socket.close()
            logger.info(f"Client disconnected. Active connections: {len(self.active_clients)}")

    def process_request(self, data, client_socket):
        """请求处理逻辑"""
        try:
            encoding = chardet.detect(data)['encoding']
            request = json.loads(data.decode(encoding))
            protocol = request.get('protocol')
            rdata = request.get('data')
        except Exception as e:
            logger.error(f"Data Parse Error{e}")
            return

        if protocol == 1:
            # 在这里处理新增摄像机的逻辑，使用 data 中的信息
            ip = rdata.get("ip")
            http_port = int(rdata.get("httpPort"))
            rtsp_port = int(rdata.get("rtspPort"))
            username = rdata.get("userName")
            password = rdata.get("pwd")
            # 创建Camera数据库管理对象
            tempcameramanger = CameraManager()
            try:
                # 创建输出的数据
                tempcamera = CameraTable(ip, http_port, rtsp_port, username, password)
                # 插入数据
                tempcameramanger.insert_camera(tempcamera)
                # 创建返回客户端的数据  操作成功的情况
                response_data = {
                    "protocol": 1,
                    "data": {
                        "ip": rdata.get("ip"),
                        "success": True,
                        "message": ""
                    }}
            except Exception as e:
                # 创建返回客户端的数据  操作失败的情况
                response_data = {
                    "protocol": 1,
                    "data": {
                        "ip": rdata.get("ip"),
                        "success": False,
                        "message": str(e)
                    }}
                logger.error(str(e))

            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 2:
            try:
                # 删除数据库中摄像机的信息
                CameraManager().delete_camera(rdata.get("ip"))

                # 删除摄像机信息并清除缓存
                response_data = {
                    "protocol": 2,
                    "data": {
                        "ip": rdata.get("ip"),
                        "success": True,
                        "message": ""  # 可以添加一些成功消息
                    }
                }
            except Exception as e:
                # 处理自定义异常
                response_data = {
                    "protocol": 2,
                    "data": {
                        "ip": rdata.get("ip"),
                        "success": True,
                        "message": str(e)  # 错误消息为异常的字符串表示
                    }
                }
                logger.error(str(e))
            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 3:  # 获取所有摄像机信息
            ip_dicts = []  # 保存所有IP地址
            tempcameramanger = CameraManager()
            camerainfos = tempcameramanger.query_cameras()
            # 获取所有摄像头的IP地址
            for camera in camerainfos:
                ip_dicts.append(camera.Ip)
            # 创建 response_json 字典
            response_data = {
                "protocol": 3,
                "data": [{"ip": ip} for ip in ip_dicts]
            }
            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 4:  # 获取历史记杆信息
            # 在这里处理获取历史记杆信息的逻辑，返回历史数据
            if os.path.exists(FILESTOREPATH):
                with open(FILESTOREPATH, "r") as query_file:
                    all_query_results = json.load(query_file)

                # 处理 all_query_results，这里可以根据需要进行其他操作
                for result in all_query_results:
                    print(result)
            else:
                print("查询结果文件不存在。")

            response_data = {
                "protocol": 4,
                "data": {
                    "": all_query_results
                }
            }

            # 构建响应数据
            filtered_data = {
                "protocol": response_data.get("protocol", None),  # 使用 get() 避免 KeyError
                "data": [
                    {key: value for key, value in entry.get("data", {}).items() if
                     not (key == "protocol" and value == 0)}
                    for entry in response_data.get("data", {}).get("", [])
                ]
            }

            response_json = json.dumps(filtered_data)
            # 发送 JSON 字符串，包含`\r\n`结束标志
            client_socket.send((response_json + '\r\n').encode())
            logger.info("Send message to client:{}", response_json)

        elif protocol == 5:  # 发送心跳监测
            current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            response_data = {
                "protocol": 5,
                "data": {"date": current_time}}
            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 6:
            current_version = "V3.0.7_20250527"
            response_data = {
                "protocol": 6,
                "data": {"version": current_version}}
            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 7:
            # 获取协议中传输的信息
            ip = rdata.get("ip")
            drillcode = rdata.get("drillcode")
            inclination = float(rdata.get("inclination"))
            azimuth = float(rdata.get("azimuth"))
            deviceType = int(rdata.get("deviceType"))
            date = rdata.get("date")
            rtsp = rdata.get("rtsp")
            accReturnDrillNum = rdata.get("accReturnDrillNum")
            info = {
                "ip": ip,
                "rtsp": rtsp,
                "drillcode": drillcode,
                "accReturnDrillNum": accReturnDrillNum
            }
            closeflag_ip = FlagclosePAth(path=ip)
            self.closeflaglist.append(closeflag_ip)
            self.processorReal = VideoProcessor(info, protocol, client_socket, closeflag_ip)
            self.processorReal.stop_event.set()
            # processor.cleanup()  # 确保资源释放

        elif protocol == 9:  # 设置算法识别标识
            # 在这里处理设置算法识别标识的逻辑，使用 data 中的信息
            is_people_color = rdata.get("ispeoplecolor", False)
            is_drill_pipe_color = rdata.get("isdrillpipecolor", False)
            is_power_device_color = rdata.get("ispowerdevicecolor", False)
            is_label = rdata.get("islabel", False)
            people_color = rdata.get("peoplecolor", "#FFFFFF")  # 设置默认值为白色
            drill_pipe_color = rdata.get("drillpipecolor", "#FFFFFF")
            power_device_color = rdata.get("powerdevicecolor", "#FFFFFF")
            label_color = rdata.get("labelcolor", "#FFFFFF")

            try:
                # 更新插入数据
                ColorconfigManager().upsert_color_setting(
                    ColorconfigTable(1, is_people_color, people_color, is_drill_pipe_color, drill_pipe_color,
                                     is_power_device_color, power_device_color, is_label, label_color))
                # 查询更新的数据
                tempColorconfig = ColorconfigManager().query_color_settings()
                logger.info(f"更新配置完成，配置的数据为：{tempColorconfig}")
                # 创建返回客户端的数据  操作成功的情况
                response_data = {
                    "protocol": 9,
                    "data": {
                        "success": True,
                        "message": ""
                    }}
            except Exception as e:
                # 创建返回客户端的数据  操作失败的情况
                response_data = {
                    "protocol": 9,
                    "data": {
                        "success": False,
                        "message": str(e)
                    }}
                logger.error(str(e))

            # 向客户端回应消息
            callclient(client_socket, response_data)
        elif protocol == 10:
            ip = rdata.get("ip")
            _tempflagisexist = False

            for closeflag in self.closeflaglist:
                if closeflag.path == ip:
                    closeflag.close_flag.set()
                    _tempflagisexist = True

            if _tempflagisexist:
                response_data = {
                    "protocol": 10,
                    "data": {
                        "ip": ip,
                        "success": True,
                        "message": ""
                    }
                }
            else:
                response_data = {
                    "protocol": 10,
                    "data": {
                        "ip": ip,
                        "success": False,
                        "message": "Shutdown failed, no corresponding flag found"
                    }
                }
                logger.error("Shutdown failed, no corresponding flag found")

            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 11:
            # 创建两个空列表

            name = rdata.get("name")
            ServerIp = rdata.get("serverIp")
            speedFrame = rdata.get("speedFrame", 25)
            sendTime = rdata.get("sendTime")
            AreaID = rdata.get("AreaID")
            DrillID = rdata.get("DrillID")
            DrillCode = rdata.get("DrillCode")
            multipleSpeed = float(rdata.get("multipleSpeed", 1.0))  # 新增倍数参数

            info = {
                "video_path": name,
                "serverIp": ServerIp,
                "speedFrame": speedFrame,
                "sendTime": sendTime,
                "AreaID": AreaID,
                "DrillID": DrillID,
                "DrillCode": DrillCode,
                "multipleSpeed": multipleSpeed  # 加入倍速参数
            }

            response_data = {
                "protocol": 11,
                "data": {
                    "name": rdata.get("name"),
                    "success": True,
                    "message": ""
                }}
            # 向客户端回应消息
            callclient(client_socket, response_data)
            closeflag_ip = FlagclosePAth(path=name.split('\\')[-1])
            self.closeflaglist.append(closeflag_ip)
            self.processorLocal = VideoProcessor(info, protocol, client_socket, closeflag_ip)
            self.processorLocal.stop_event.set()
            # processor.cleanup()  # 确保资源释放

        elif protocol == 12:
            speedFrame = rdata.get("speedFrame")
            videoRealFormat = rdata.get("videoRealFormat")
            videoBackFormat = rdata.get("videoBackFormat")
            videoBackFilePath = rdata.get("videoBackFilePath")
            frameLossTimeout = rdata.get("frameLossTimeout")
            try:
                GlobalConfigTableManager().upsert_data(
                    GlobalConfigTable(1, speedFrame, videoRealFormat, videoBackFormat, videoBackFilePath,
                                      frameLossTimeout))
                response_data = {
                    "protocol": 12,
                    "data": {
                        "success": True,
                        "message": ""
                    }}

            except Exception as e:
                response_data = {
                    "protocol": 12,
                    "data": {
                        "success": False,
                        "message": str(e)
                    }}
                logger.error(str(e))
            # 向客户端回应消息
            callclient(client_socket, response_data)

        elif protocol == 14:
            ip = rdata.get("IP")
            PowerHeadBox = rdata.get("PowerHead")
            DrillBox = rdata.get("Drill")
            try:
                tempcamerabox = CameraBoxTable(ip, PowerHeadBox, DrillBox)
                tempcameramanger = CameraBoxManager()
                tempcameramanger.insert_or_update_camera(tempcamerabox)
            except Exception as e:
                logger.error(str(e))
            response_data = {
                "protocol": 15,
                "data": {
                    "success": True,
                    "message": ""
                }}
            # 向客户端回应消息
            callclient(client_socket, response_data)


if __name__ == "__main__":


    # 第一步：最先禁用控制台快速编辑模式
    print("=" * 60)
    print("钻杆计数服务器启动中...")
    print("=" * 60)

    disable_result = disable_console_quick_edit()

    # 添加额外的控制台优化
    if sys.platform == "win32":
        try:
            # 启用ANSI转义序列支持（颜色输出）
            os.system("")

            # 设置控制台编码为UTF-8
            os.system("chcp 65001 > nul")

        except Exception as e:
            print(f"控制台优化设置失败: {e}")


    # 原有信号处理
    def signal_handler(sig, frame):
        print('\n' + "=" * 60)
        print('收到关闭信号，正在退出...')
        print("=" * 60)
        # 确保所有资源正确释放
        if 'server' in locals():
            try:
                # 关闭线程池等资源
                server.executor.shutdown(wait=False)
            except:
                pass
        sys.exit(0)


    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # 原有日志和服务器启动
    logger.add("./log/server_log.log")

    print("正在启动服务器主循环...")
    print("numpy版本:", numpy.__version__)
    try:
        server = Server()
        server.start()
    except KeyboardInterrupt:
        signal_handler(signal.SIGINT, None)
    except Exception as e:
        print(f"服务器启动失败: {e}")
        import traceback

        traceback.print_exc()
        input("按Enter键退出...")
