#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AMCL 初始位姿容错窗口测试

方法：对每个偏移量，给 AMCL 一个偏离真值 N 米的初始位姿，
用 request_nomotion_update 强制它重采样若干次，读取收敛后的位姿，
计算与真值的偏差和协方差。偏差小说明修正成功。

真值来源：Gazebo 世界坐标 + 地图偏移 (-3.505, -9.34)
机器人世界坐标 (9.7476, 9.5003) -> map (6.2426, 0.1603)
"""

import math
import time
import csv
import sys

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseWithCovarianceStamped
from std_srvs.srv import Empty

NS = '/red_standard_robot1'
# 真值由命令行传入: python3 amcl_tolerance_test.py <truth_x> <truth_y> [out_csv]
# 不传则退回上一轮的硬编码值（机器人世界坐标 9.7476, 9.5003 换算结果）
TRUTH = (6.2426, 0.1603)          # map 系真值
OFFSETS = [0.0, 0.5, 1.0, 2.0, 3.0, 5.0]
MAX_UPDATES = 30                  # 每个点最多强制更新次数
CHECK_EVERY = 5                   # 每几次检查一次是否已收敛
CONV_TOL = 0.15                   # 误差小于此值视为收敛，提前停止
INTERVAL = 1.0                    # 每次更新后等待秒数
OUT_CSV = '/home/drexel/essay_realization/.tmp/amcl_tolerance.csv'


class Tester(Node):
    def __init__(self):
        super().__init__('amcl_tolerance_tester')
        self.latest = None
        self.pub = self.create_publisher(
            PoseWithCovarianceStamped, f'{NS}/initialpose', 10)
        self.create_subscription(
            PoseWithCovarianceStamped, f'{NS}/amcl_pose', self.cb, 10)
        self.cli = self.create_client(Empty, f'{NS}/request_nomotion_update')
        while not self.cli.wait_for_service(timeout_sec=1.0):
            print('等待 request_nomotion_update 服务...')
        print('服务就绪')

    def cb(self, msg):
        self.latest = msg

    def set_pose(self, x, y):
        m = PoseWithCovarianceStamped()
        m.header.frame_id = 'map'
        m.header.stamp = self.get_clock().now().to_msg()
        m.pose.pose.position.x = x
        m.pose.pose.position.y = y
        m.pose.pose.orientation.w = 1.0
        c = [0.0] * 36
        c[0] = 0.25
        c[7] = 0.25
        c[35] = 0.068
        m.pose.covariance = c
        self.pub.publish(m)


def spin_for(node, seconds):
    t0 = time.time()
    while time.time() - t0 < seconds:
        rclpy.spin_once(node, timeout_sec=0.1)


def main():
    global TRUTH, OUT_CSV
    if len(sys.argv) >= 3:
        TRUTH = (float(sys.argv[1]), float(sys.argv[2]))
    if len(sys.argv) >= 4:
        OUT_CSV = sys.argv[3]
    print(f'真值 TRUTH = {TRUTH}')
    print(f'输出 CSV = {OUT_CSV}')

    rclpy.init()
    node = Tester()
    rows = []
    for off in OFFSETS:
        gx, gy = TRUTH[0] + off, TRUTH[1]
        node.latest = None
        node.set_pose(gx, gy)
        spin_for(node, 0.8)

        used = 0
        for i in range(1, MAX_UPDATES + 1):
            fut = node.cli.call_async(Empty.Request())
            rclpy.spin_until_future_complete(node, fut, timeout_sec=2.0)
            spin_for(node, INTERVAL)
            used = i
            if i % CHECK_EVERY == 0 and node.latest is not None:
                pp = node.latest.pose.pose.position
                if math.hypot(pp.x - TRUTH[0], pp.y - TRUTH[1]) < CONV_TOL:
                    break

        if node.latest is None:
            print(f'偏移 {off:.1f} m -> 未收到 amcl_pose')
            rows.append([off, 'NA', 'NA', 'NA', 'NA', used])
            continue

        p = node.latest.pose.pose.position
        cov = node.latest.pose.covariance
        err = math.hypot(p.x - TRUTH[0], p.y - TRUTH[1])
        print(f'偏移 {off:.1f} m -> 收敛 ({p.x:.3f}, {p.y:.3f})  '
              f'误差 {err:.3f} m  cov_x+cov_y {cov[0] + cov[7]:.4f}  '
              f'更新 {used} 次')
        rows.append([off, round(p.x, 4), round(p.y, 4),
                     round(err, 4), round(cov[0] + cov[7], 4), used])

    with open(OUT_CSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['offset_m', 'converged_x', 'converged_y',
                    'error_m', 'cov_xy_sum', 'updates_used'])
        w.writerows(rows)
    print(f'\nCSV 已写入 {OUT_CSV}')

    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
