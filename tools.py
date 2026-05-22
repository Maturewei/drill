import cv2
import threading
from loguru import logger
import json
import os
import sys
import subprocess as sp
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import os
import re



WINDOW_SIZE = 30  # 检测窗口总帧数（前15+后15）
ANGLE_THRESHOLD = 25  # 角度变化阈值（度）
COOLDOWN_FRAMES = 30  # 冷却帧数（避免重复计数）
FILESTOREPATH = "all_data_cache.json"

# def create_folder(video_url):
#     # 构建目标路径
#     original_path = video_url.replace('\\', '/')  # 统一路径分隔符
#     parts = original_path.split('/video/')  # 分割路径
#
#     if len(parts) < 2:
#         raise ValueError("视频路径不符合规范，缺少'/video/'目录层级")
#
#     # 提取目标子路径
#     target_subpath = parts[1]
#
#     # 构建完整目标路径
#     target_dir = os.path.normpath(
#         os.path.join(r"D:\aiLocalVideo", os.path.dirname(target_subpath))
#     )
#
#     # 确保目标目录存在
#     os.makedirs(target_dir, exist_ok=True)
#     logger.debug(f"创建输出目录：{target_dir}")
#     return target_dir

def create_folder(video_url):
    # 统一路径分隔符并保留原始大小写
    original_path = video_url.replace('\\', '/')

    # 使用正则表达式定位需要替换的部分
    match = re.search(r'(?i)(.*?)/video/(.*)', original_path)

    if not match:
        raise ValueError("视频路径不符合规范，缺少'/video/'目录层级（不区分大小写）")

    # 获取两个匹配部分：前缀和后缀
    path_prefix = match.group(1)  # "C:/Users/ProjectX"
    path_suffix = match.group(2)  # "output/sample.mp4"

    # 创建替换后的完整路径
    # 直接替换"/video/"为"/aiVideo/"
    modified_path = f"{path_prefix}/aiVideo/{path_suffix}"

    # 提取目标目录（去除文件名）
    target_dir = os.path.dirname(modified_path)

    # 确保目标目录存在
    os.makedirs(target_dir, exist_ok=True)
    logger.debug(f"创建输出目录：{target_dir}")
    return target_dir




def calculate_rotated_box(points):
    # 计算中心点坐标
    cx = sum(p[0] for p in points) / 4
    cy = sum(p[1] for p in points) / 4

    # 将坐标转换为相对于中心点的向量
    vectors = [(p[0] - cx, p[1] - cy) for p in points]

    # 计算向量的极角（角度）
    angles = [math.atan2(y, x) * 180 / math.pi for x, y in vectors]

    # 找到最小和最大角度对应的向量
    min_angle = min(angles)
    max_angle = max(angles)

    # 计算宽和高
    width = max(abs(x * math.cos(math.radians(min_angle))) +
               abs(y * math.sin(math.radians(min_angle))) for x, y in vectors)
    height = max(abs(x * math.cos(math.radians(max_angle))) +
                 abs(y * math.sin(math.radians(max_angle))) for x, y in vectors)
    value = max(width,height)

    return value

class FixedSizeList:
    def __init__(self, capacity=6):
        self.capacity = capacity
        self.items = []

    def add(self, item):
        if len(self.items) >= self.capacity:
            self.items.pop(0)  # Remove the oldest item
        self.items.append(item)

    def pop_first_n(self, n=5):
        n = min(n, len(self.items))  # Ensure n is not greater than the list length
        self.items = self.items[n:]  # Remove the first n elements

    def __getitem__(self, index):
        return self.items[index]

    def __setitem__(self, index, value):
        self.items[index] = value

    def __str__(self):
        return str(self.items)

    def __len__(self):
        return len(self.items)


def receive_until_crlf(client_socket):
    data = b""
    while True:
        chunk = client_socket.recv(1)
        if chunk == b'\r':
            next_byte = client_socket.recv(1)
            if next_byte == b'\n':
                index_of_brace = data.find(b'{')
                if index_of_brace != -1:
                    data = b'{' + data[index_of_brace + 1:]
                break
            data += chunk + next_byte
        else:
            data += chunk
    return data

class FlagclosePAth():
    def __init__(self,path):
        self.close_flag = threading.Event()
        self.path = path

def save_current_begin_time(filename, current_time):
    with open(filename, 'w') as file:
        file.write(current_time)

def read_current_begin_time(filename):
    try:
        with open(filename, 'r') as file:
            return file.read().strip()
    except FileNotFoundError:
        return None

def hextobgr(hex_color):
    # 将十六进制颜色码转换为BGR格式
    hex_color = hex_color.lstrip('#')
    rgb = tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return rgb[::-1]  # 反转RGB为BGR

# 计数算法相关，计算检测框的宽度
def calculate_length(det_res):
    # box_width初始化为零，检测结果中没有drill_gan的框，则这个数为1
    box_width = 1
    max_conf = -1
    for res in det_res:
        # 得到检测框的信息
        class_name, conf, position = res['class'], res['conf'], res['position']
        # 如果当前检测框的置信度大于目前记录的最大置信度
        if conf > max_conf and class_name == "PowerHead_Drill":
            # 更新最大置信度
            max_conf = conf
            # 计算当前框的宽度和高度
            box_width = position[2]
    return int(box_width)

def calc_drill(value):
    if value >= 0.5 or value <= -0.3:
        return True

def panduantiaobian(x,list):
    maxvalue = 0
    ratio = 0
    for index,item in enumerate(list):
        if item * x <= 0 and abs(item)>maxvalue:  # 判断是否为异号，若为异号，则取绝对值
            maxvalue = abs(item)
    # 计算比值
    ratio = (abs(x) - maxvalue)/abs(x)
    return ratio

def map_coordinates(original_coords, src_w=1920, src_h=1080, dst_w=720, dst_h=480):
    x_scale = dst_w / src_w
    y_scale = dst_h / src_h
    return [round(c * (x_scale if i%2==0 else y_scale)) for i, c in enumerate(original_coords)]


def calculate_brightness(image, x, y, width, height):
    # 计算指定区域的亮度
    region = image[y:y + height, x:x + width]
    gray_region = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    brightness = cv2.mean(gray_region)[0]
    return brightness

def draw_box(img, det_res, tempColorconfig):
    # 定义文字字体，使用较粗的字体类型
    font = cv2.FONT_HERSHEY_DUPLEX  # 改为较粗的字体类型
    # 调整字体大小
    font_size = 0.9  # 字体大小稍大一些
    # 定义颜色 (BGR格式)
    font_color = hextobgr(tempColorconfig.LabelColor)
    # 定义边框的厚度
    box_thickness = 2
    font_thickness = 2  # 增加文字厚度
    img_height, img_width, _ = img.shape  # 获取图像的宽高信息
    for res in det_res:
        # 得到检测框的信息
        class_name, conf, position = res['class'], res['conf'], res['position']
        # 如果全局配置中不显示人的检测框，则跳过
        if not tempColorconfig.IsPeopleColor and class_name == "people":
            continue
        # 如果全局配置中不显示冲击动力头的检测框，则跳过
        if not tempColorconfig.IsPowerDeviceColor and class_name == "PowerHead_Drill":
            continue
        if class_name == "PowerHead_Drill":
            BoxxColor = hextobgr(tempColorconfig.PowerDeviceColor)
        else:
            BoxxColor = hextobgr(tempColorconfig.PeopleColor)
        # 左上角和右下角坐标
        start_point = (position[0], position[1])
        end_point = (position[0] + position[2], position[1] + position[3])
        # 画检测框
        if tempColorconfig.IsPowerDeviceColor:
            cv2.rectangle(img, start_point, end_point, BoxxColor, box_thickness)
        # 设置文本信息
        label_text = f'Class: {class_name} {float(conf):.2f}'
        # 获取文本尺寸 (width, height)
        text_size = cv2.getTextSize(label_text, font, font_size, font_thickness)[0]
        # 计算文本框的位置，将文本背景框紧贴检测框顶部
        text_x = max(start_point[0], 0)
        text_y = max(start_point[1], text_size[1])  # 让文本背景框紧贴检测框
        # 画出填充的矩形背景框，使其紧贴检测框
        cv2.rectangle(img,
                      (text_x, text_y - text_size[1]),  # 文本矩形框的左上角
                      (text_x + text_size[0], text_y + box_thickness),  # 文本矩形框的右下角
                      BoxxColor,
                      thickness=cv2.FILLED)  # 填充矩形框
        # 将文字放在背景矩形框上
        cv2.putText(img, label_text, (text_x, text_y), font,
                    font_size, font_color, font_thickness)
    return img



# def draw_text(frame, tuizuan, shangzuan, conf, modelID, algorithmID):
#     text1 = f"退钻根数:{tuizuan}"
#     text2 = f"进钻根数:{shangzuan}"
#     text3 = f"置信度:{conf}"
#     text4 = f"模型版本号:{modelID}"
#     text5 = f"计数算法版本号:{algorithmID}"
#
#
#     # 计算每行文本大小
#     font = ImageFont.truetype("simhei.ttf", 28)  # 使用黑体字体，大小为20
#     image_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
#     try:
#         draw = ImageDraw.Draw(image_pil)
#         text_width1, text_height1 = draw.textsize(text1, font=font)
#         text_width2, text_height2 = draw.textsize(text2, font=font)
#         text_width3, text_height3 = draw.textsize(text3, font=font)
#     except Exception as e:
#         logger.error("Error:{}", e)
#     # 找出最长文本的宽度
#     max_width = max(text_width1, text_width2, text_width3)
#     # 文本位置
#     text_x = 20
#     text_y_1 = frame.shape[0] - text_height1 - 10
#     text_y_2 = text_y_1 - 28
#     text_y_3 = text_y_2 - 28
#     # 转换回OpenCV格式以计算亮度
#     frae = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)
#     # 计算每个文本区域的亮度，自动选择字体颜色
#     brightness1 = calculate_brightness(frame, text_x, text_y_1, max_width, text_height1)
#     text_color1 = (0, 0, 0) if brightness1 > 128 else (255, 255, 255)
#     brightness2 = calculate_brightness(frame, text_x, text_y_2, max_width, text_height2)
#     text_color2 = (0, 0, 0) if brightness2 > 128 else (255, 255, 255)
#     brightness3 = calculate_brightness(frame, text_x, text_y_3, max_width, text_height3)
#     text_color3 = (0, 0, 0) if brightness3 > 128 else (255, 255, 255)
#     # 转换回PIL格式以绘制文字
#     frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
#     image_pil = Image.fromarray(frame)
#     draw = ImageDraw.Draw(image_pil)
#     # 绘制文字
#     draw.text((text_x, text_y_1), text1, fill=text_color1, font=font)
#     draw.text((text_x, text_y_2), text2, fill=text_color2, font=font)
#     draw.text((text_x, text_y_3), text3, fill=text_color3, font=font)
#     # 转换回OpenCV格式
#     frame = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)
#     return frame
def draw_text(frame, tuizuan, shangzuan, conf, modelID, algorithmID, frameID):
    text1 = f"退钻根数:{tuizuan}"
    text2 = f"进钻根数:{shangzuan}"
    text3 = f"置信度:{conf}"
    text4 = f"模型版本号:{modelID}"
    text5 = f"计数算法版本号:{algorithmID}"
    text6 = f"当前帧ID:{frameID}"

    # 加载字体
    try:
        font = ImageFont.truetype("simhei.ttf", 28)
    except IOError as e:
        logger.error("字体加载失败: {}", e)
        return frame

    # 将OpenCV图像转PIL格式（RGB）
    image_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image_pil)

    # 计算所有文本的尺寸
    '''
    text_width1, text_height1 = draw.textsize(text1, font=font)
    text_width2, text_height2 = draw.textsize(text2, font=font)
    text_width3, text_height3 = draw.textsize(text3, font=font)
    text_width4, text_height4 = draw.textsize(text4, font=font)
    text_width5, text_height5 = draw.textsize(text5, font=font)
    text_width6, text_height6 = draw.textsize(text6, font=font)
    '''
    # 计算所有文本的尺寸
    bbox1 = draw.textbbox((0, 0), text1, font=font)
    text_width1, text_height1 = bbox1[2] - bbox1[0], bbox1[3] - bbox1[1]

    bbox2 = draw.textbbox((0, 0), text2, font=font)
    text_width2, text_height2 = bbox2[2] - bbox2[0], bbox2[3] - bbox2[1]

    bbox3 = draw.textbbox((0, 0), text3, font=font)
    text_width3, text_height3 = bbox3[2] - bbox3[0], bbox3[3] - bbox3[1]

    bbox4 = draw.textbbox((0, 0), text4, font=font)
    text_width4, text_height4 = bbox4[2] - bbox4[0], bbox4[3] - bbox4[1]

    bbox5 = draw.textbbox((0, 0), text5, font=font)
    text_width5, text_height5 = bbox5[2] - bbox5[0], bbox5[3] - bbox5[1]

    bbox6 = draw.textbbox((0, 0), text6, font=font)
    text_width6, text_height6 = bbox6[2] - bbox6[0], bbox6[3] - bbox6[1]

    # 找出最长文本的宽度
    max_width = max(text_width1, text_width2, text_width3, text_width4, text_width5, text_width6)

    # 计算文本垂直位置（从下往上排列）
    spacing = 5  # 行间距5像素
    text_x = 20  # 左侧留20像素边距
    text_y = frame.shape[0] - 10  # 初始位置：底部向上10像素

    # 倒序计算每行位置（从下往上）
    text_y -= text_height1
    text_y_1 = text_y
    text_y -= (text_height2 + spacing)
    text_y_2 = text_y
    text_y -= (text_height3 + spacing)
    text_y_3 = text_y
    text_y -= (text_height4 + spacing)
    text_y_4 = text_y
    text_y -= (text_height5 + spacing)
    text_y_5 = text_y
    text_y -= (text_height6 + spacing)
    text_y_6 = text_y


    # 将PIL图像转回OpenCV格式（用于亮度计算）
    frame_bgr = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)

    # 计算所有文本区域亮度
    def get_brightness(y, height):
        return calculate_brightness(frame_bgr, text_x, y, max_width, height)

    brightness1 = get_brightness(text_y_1, text_height1)
    brightness2 = get_brightness(text_y_2, text_height2)
    brightness3 = get_brightness(text_y_3, text_height3)
    brightness4 = get_brightness(text_y_4, text_height4)
    brightness5 = get_brightness(text_y_5, text_height5)
    brightness6 = get_brightness(text_y_6, text_height5)

    # 确定所有文本颜色
    text_colors = [
        (0, 0, 0) if b > 128 else (255, 255, 255)
        for b in [brightness1, brightness2, brightness3, brightness4, brightness5, brightness6]
    ]

    # 重新转换为PIL绘制（避免之前计算的图像影响）
    image_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image_pil)

    # 绘制所有文本
    texts = [text1, text2, text3, text4, text5, text6]
    text_ys = [text_y_1, text_y_2, text_y_3, text_y_4, text_y_5, text_y_6]
    for text, y, color in zip(texts, text_ys, text_colors):
        draw.text((text_x, y), text, fill=color, font=font)

    # 转换回OpenCV格式
    frame = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)
    return frame

def calculate_ratio(det_res):
    # 初始化最大置信度为-1（表示没有任何检测结果）和宽高比为1
    max_conf = -1
    aspect_ratio = 1
    for res in det_res:
        # 得到检测框的信息
        class_name, conf, position = res['class'], res['conf'], res['position']
        # 如果当前检测框的置信度大于目前记录的最大置信度
        if conf > max_conf:
            # 更新最大置信度
            max_conf = conf
            # 计算当前框的宽度和高度
            box_width = position[2]
            box_height = position[3]
            # 计算宽高比
            aspect_ratio = box_width / box_height if box_height != 0 else 0
    return aspect_ratio

def callclient(client_socket,response_data):
    response_json = json.dumps(response_data)
    # 发送 JSON 字符串，包含`\r\n`结束标志
    client_socket.send((response_json + '\r\n').encode())
    logger.info("Send message to client:{}", response_json)


def read_path(image_path):
    # 将图片路径转换为绝对路径
    abs_path = os.path.abspath(image_path)
    # 将路径转为系统默认编码，通常为utf-8
    if type(abs_path) != str:
        if type(abs_path) == str:
            abs_path = abs_path.encode(sys.getfilesystemencoding())

# 使用传入的两个框坐标在图像上创建遮罩
# 点的顺序：左上、右上、右下、左下。
def mask_image(image, box1, box2):
    # 创建一个与图像大小相同的黑色遮罩
    mask = np.zeros(image.shape[:2], dtype=np.uint8)
    # 将两个框的区域在遮罩上设置为白色（255）
    cv2.fillPoly(mask, [np.array(box1).reshape((-1, 1, 2))], 255)
    cv2.fillPoly(mask, [np.array(box2).reshape((-1, 1, 2))], 255)
    # 使用遮罩将图像中框之外的区域设置为黑色
    masked_image = cv2.bitwise_and(image, image, mask=mask)
    return masked_image, image

# 计算区域的亮度


def draw_maskboxes(image, box1, box2, color=(0, 0, 255), thickness=2):
    # 绘制第一个框
    box1_points = np.array(box1, dtype=np.int32).reshape((-1, 1, 2))
    image_with_boxes = cv2.polylines(image, [box1_points], isClosed=True, color=color, thickness=thickness)
    # 绘制第二个框
    box2_points = np.array(box2, dtype=np.int32).reshape((-1, 1, 2))
    image_with_boxes = cv2.polylines(image_with_boxes, [box2_points], isClosed=True, color=color, thickness=thickness)
    # 计算第一个框左上角区域的亮度，自动选择字体颜色
    x1, y1 = box1[0], box1[1]
    brightness1 = calculate_brightness(image_with_boxes, x1, y1 - 30, 100, 30)
    text_color1 = (0, 0, 0) if brightness1 > 128 else (255, 255, 255)
    # 计算第二个框左上角区域的亮度，自动选择字体颜色
    x2, y2 = box2[0], box2[1]
    brightness2 = calculate_brightness(image_with_boxes, x2, y2 - 30, 100, 30)
    text_color2 = (0, 0, 0) if brightness2 > 128 else (255, 255, 255)
    # 在第一个框上写文字
    image_with_boxes = cv2.cvtColor(image_with_boxes, cv2.COLOR_BGR2RGB)  # 转换为RGB格式
    image_pil = Image.fromarray(image_with_boxes)
    draw = ImageDraw.Draw(image_pil)
    font = ImageFont.truetype("simhei.ttf", 28)  # 设置字体和大小
    draw.text((x1, y1 - 30), "冲击动力头区域", fill=text_color1, font=font)  # 在框上写文字
    # 在第二个框上写文字
    draw.text((x2, y2 - 30), "钻杆区域", fill=text_color2, font=font)  # 在框上写文字
    image_with_boxes = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)  # 转换回BGR格式
    return image_with_boxes


def draw_maskboxes_optimized(image, boxes, labels=None, colors=None, thickness=2, font_path="simhei.ttf", font_size=28):
    """
    优化后的多目标框绘制函数，支持不同颜色和标签

    参数:
    - image: 输入图像
    - boxes: 框的列表，每个框为点坐标列表 [[(x1,y1), (x2,y2), ...], ...]
    - labels: 标签列表，与boxes一一对应
    - colors: 颜色列表，支持多种格式 [(B,G,R), ...] 或颜色名称
    - thickness: 线宽
    - font_path: 字体路径
    - font_size: 字体大小
    """
    # 参数验证和默认值设置
    if labels is None:
        labels = [f"区域_{i + 1}" for i in range(len(boxes))]

    if colors is None:
        # 使用预定义的区分度高的颜色[2,3](@ref)
        colors = [(0, 0, 255), (0, 255, 0), (255, 0, 0), (255, 255, 0),
                  (255, 0, 255), (0, 255, 255), (128, 0, 128)]
        colors = colors[:len(boxes)]

    # 确保颜色数量与框数量匹配
    if len(colors) < len(boxes):
        colors = colors * (len(boxes) // len(colors) + 1)
    colors = colors[:len(boxes)]

    image_with_boxes = image.copy()

    # 先计算所有文本位置和颜色（在原始图像上计算）
    text_properties = []
    for i, box in enumerate(boxes):
        if len(box) == 0:
            continue

        # 计算文本位置（框的左上角）
        x_min = min(point[0] for point in box)
        y_min = min(point[1] for point in box)

        # 计算文本区域亮度[5](@ref)
        text_x = max(0, x_min)
        text_y = max(0, y_min - 30)
        brightness = calculate_brightness(image, text_x, text_y, 100, 30)
        text_color = (0, 0, 0) if brightness > 128 else (255, 255, 255)

        text_properties.append({
            'position': (text_x, text_y),
            'text_color': text_color
        })

    # 绘制所有框
    for i, box in enumerate(boxes):
        if len(box) == 0:
            continue

        # 转换颜色格式（确保是BGR元组）
        color = colors[i]
        if isinstance(color, str):
            # 支持颜色名称
            color_map = {'red': (0, 0, 255), 'green': (0, 255, 0), 'blue': (255, 0, 0),
                         'yellow': (0, 255, 255), 'cyan': (255, 255, 0), 'magenta': (255, 0, 255)}
            color = color_map.get(color.lower(), (0, 0, 255))

        # 转换为整数元组
        color_tuple = tuple(int(c) for c in color)

        # 绘制多边形框[1,8](@ref)
        box_points = np.array(box, dtype=np.int32).reshape((-1, 1, 2))
        image_with_boxes = cv2.polylines(image_with_boxes, [box_points],
                                         isClosed=True, color=color_tuple, thickness=thickness)

    # 使用PIL添加文本（支持中文）
    image_with_boxes = cv2.cvtColor(image_with_boxes, cv2.COLOR_BGR2RGB)
    image_pil = Image.fromarray(image_with_boxes)
    draw = ImageDraw.Draw(image_pil)

    try:
        font = ImageFont.truetype(font_path, font_size)
    except:
        font = ImageFont.load_default()

    for i, (label, text_prop) in enumerate(zip(labels, text_properties)):
        draw.text(text_prop['position'], label, fill=text_prop['text_color'], font=font)

    # 转换回BGR格式
    image_with_boxes = cv2.cvtColor(np.array(image_pil), cv2.COLOR_RGB2BGR)

    return image_with_boxes

