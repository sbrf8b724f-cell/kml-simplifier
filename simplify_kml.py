#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KML Path Simplifier (增强版)
- 使用 Douglas-Peucker 算法简化路径（保留高度）
- 强制保留所有“连续相同高度段”的首尾点（避免水平巡航段被过度简化）
- 输出标准 KML <LineString> 格式，兼容 RFS 模拟飞行
Chemystery - RFS - Air China
"""

import xml.etree.ElementTree as ET
import math
import sys

KML_NS = {'kml': 'http://www.opengis.net/kml/2.2'}
ET.register_namespace('', KML_NS['kml'])


# ---------- 几何辅助函数 ----------
def haversine_distance(lon1, lat1, lon2, lat2):
    """球面距离（米）"""
    R = 6371000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi/2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c


def point_line_distance(lon, lat, lon1, lat1, lon2, lat2):
    """点到线段的最短距离（米）"""
    seg_len = haversine_distance(lon1, lat1, lon2, lat2)
    if seg_len < 1e-6:
        return haversine_distance(lon, lat, lon1, lat1)

    # 平面投影近似（局部精度足够）
    cos_lat = math.cos(math.radians((lat1 + lat2) / 2))
    x1 = lon1 * 111320 * cos_lat
    y1 = lat1 * 111320
    x2 = lon2 * 111320 * cos_lat
    y2 = lat2 * 111320
    x0 = lon * 111320 * cos_lat
    y0 = lat * 111320

    A = x0 - x1
    B = y0 - y1
    C = x2 - x1
    D = y2 - y1
    dot = A*C + B*D
    len2 = C*C + D*D
    if len2 == 0:
        return math.hypot(A, B)
    t = dot / len2
    if t < 0:
        proj_x, proj_y = x1, y1
    elif t > 1:
        proj_x, proj_y = x2, y2
    else:
        proj_x = x1 + t * C
        proj_y = y1 + t * D
    return math.hypot(x0 - proj_x, y0 - proj_y)


# ---------- Douglas-Peucker 简化 ----------
def douglas_peucker(points, epsilon, mandatory_indices=None):
    """
    Douglas-Peucker 简化算法
    points: [(lon,lat,alt), ...]
    epsilon: 容差（米）
    mandatory_indices: 必须保留的原始点索引集合（set）
    返回简化后的点列表
    """
    if len(points) <= 2:
        return points[:]

    # 如果强制保留集合包含了首尾之外的点，需要特殊处理：递归分段时强制保留点不能删
    # 简化策略：找到最远点，如果该点必须保留，则无论如何都保留；否则按容差判断。
    dmax = 0
    index = -1
    for i in range(1, len(points)-1):
        d = point_line_distance(points[i][0], points[i][1],
                                points[0][0], points[0][1],
                                points[-1][0], points[-1][1])
        if d > dmax:
            dmax = d
            index = i

    # 判断是否分割：要么距离超限，要么中间点必须保留
    if mandatory_indices and index != -1:
        global_idx_start = getattr(douglas_peucker, 'base_idx_offset', 0)
        # 需要知道当前片段在原始点中的实际索引
        # 为了简化，我们改为在递归时传递真实索引列表
        pass  # 下面用更清晰的重构方式

    # 原始算法（不考虑强制保留）
    if dmax > epsilon:
        left = douglas_peucker(points[:index+1], epsilon)
        right = douglas_peucker(points[index:], epsilon)
        return left[:-1] + right
    else:
        return [points[0], points[-1]]


# 更完善的版本：传递原始索引列表，以便判断强制保留
def douglas_peucker_with_mandatory(points, epsilon, mandatory_set, indices):
    """
    points: 点列表（当前片段）
    epsilon: 容差
    mandatory_set: 原始点索引集合（全局）
    indices: 当前片段各点在原始点中的索引列表
    """
    if len(points) <= 2:
        return points[:], indices[:]

    # 找到最远点
    dmax = 0
    idx_in_segment = -1
    for i in range(1, len(points)-1):
        d = point_line_distance(points[i][0], points[i][1],
                                points[0][0], points[0][1],
                                points[-1][0], points[-1][1])
        if d > dmax:
            dmax = d
            idx_in_segment = i

    # 检查该点是否必须保留
    global_idx = indices[idx_in_segment]
    must_keep = global_idx in mandatory_set

    if dmax > epsilon or must_keep:
        left_pts, left_idx = douglas_peucker_with_mandatory(points[:idx_in_segment+1], epsilon, mandatory_set, indices[:idx_in_segment+1])
        right_pts, right_idx = douglas_peucker_with_mandatory(points[idx_in_segment:], epsilon, mandatory_set, indices[idx_in_segment:])
        # 合并时去掉重复的端点
        return left_pts[:-1] + right_pts, left_idx[:-1] + right_idx
    else:
        return [points[0], points[-1]], [indices[0], indices[-1]]


# ---------- 强制保留点计算 ----------
def get_mandatory_indices(points):
    """
    标记所有必须保留的原始点索引
    规则：对于连续相同高度的一段（长度>=2），强制保留该段的首点和尾点。
    points: [(lon,lat,alt), ...]
    返回 set 包含必须保留的原始索引
    """
    if len(points) < 2:
        return set()
    mandatory = set()
    i = 0
    n = len(points)
    while i < n:
        j = i
        while j < n and abs(points[j][2] - points[i][2]) < 0.1:  # 高度相同（允许微小误差）
            j += 1
        segment_len = j - i
        if segment_len >= 2:
            mandatory.add(i)      # 首点
            mandatory.add(j-1)    # 尾点
        i = j
    return mandatory


# ---------- 合并简化结果与强制保留点 ----------
def merge_with_mandatory(original_points, simplified_points, mandatory_indices):
    """
    将简化结果与强制保留点合并，保持原始顺序，去除重复
    simplified_points: Douglas-Peucker 简化后的点列表
    mandatory_indices: 必须保留的原始点索引集合
    返回合并后的点列表
    """
    # 建立简化点的坐标到原始索引的映射（近似匹配）
    # 更可靠的方法：直接从原始点中选取所有必须保留的点 + 简化点，然后按原始顺序去重
    keep_set = set()
    # 添加简化点（通过坐标匹配找到原始索引）
    for sp in simplified_points:
        for idx, op in enumerate(original_points):
            if abs(sp[0]-op[0]) < 1e-8 and abs(sp[1]-op[1]) < 1e-8 and abs(sp[2]-op[2]) < 0.1:
                keep_set.add(idx)
                break
    # 添加强制保留点
    keep_set.update(mandatory_indices)

    # 按原始顺序输出
    result = [original_points[i] for i in sorted(keep_set)]
    return result


# ---------- KML 解析与写入 ----------
def parse_coordinates(coords_str):
    """解析 KML 坐标字符串为 [(lon,lat,alt), ...]"""
    coords_list = []
    for token in coords_str.strip().split():
        if ',' in token:
            parts = token.strip().split(',')
            if len(parts) >= 3:
                coords_list.append((float(parts[0]), float(parts[1]), float(parts[2])))
            elif len(parts) == 2:
                coords_list.append((float(parts[0]), float(parts[1]), 0.0))
    return coords_list


def format_coordinates(coords_list):
    """格式化坐标列表为 KML 字符串"""
    lines = []
    for lon, lat, alt in coords_list:
        lines.append(f"{lon:.10f},{lat:.10f},{alt:.1f}")
    return "\n".join(lines)


def simplify_kml(input_file, output_file, epsilon_meters=1000):
    tree = ET.parse(input_file)
    root = tree.getroot()

    line_strings = root.findall('.//kml:LineString', KML_NS)
    if not line_strings:
        print("未找到 LineString 元素")
        return

    for ls in line_strings:
        coords_elem = ls.find('kml:coordinates', KML_NS)
        if coords_elem is None or not coords_elem.text:
            continue

        original_coords_str = coords_elem.text
        points = parse_coordinates(original_coords_str)
        if len(points) < 3:
            continue

        # 1. 计算强制保留的索引
        mandatory = get_mandatory_indices(points)
        print(f"强制保留点数: {len(mandatory)} (原始总数 {len(points)})")

        # 2. 执行带强制保留的 Douglas-Peucker 简化
        indices = list(range(len(points)))
        simplified_pts, _ = douglas_peucker_with_mandatory(points, epsilon_meters, mandatory, indices)

        # 3. 合并强制保留点（确保万无一失）
        final_pts = merge_with_mandatory(points, simplified_pts, mandatory)

        print(f"简化后点数: {len(final_pts)} (原 {len(points)})")

        # 4. 写回 KML
        coords_elem.text = format_coordinates(final_pts)

    tree.write(output_file, encoding='utf-8', xml_declaration=True)
    print(f"已保存至: {output_file}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python simplify_kml.py 输入.kml 输出.kml [容差(米)]")
        print("示例: python simplify_kml.py route.kml simplified.kml 5000")
        sys.exit(1)

    input_kml = sys.argv[1]
    output_kml = sys.argv[2]
    epsilon = float(sys.argv[3]) if len(sys.argv) > 3 else 1000.0

    simplify_kml(input_kml, output_kml, epsilon)