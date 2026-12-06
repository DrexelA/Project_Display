#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AMCL 收敛稳定性重复测试

对每个偏移量重复 R 次，统计误差的均值与标准差，
验证单次测量是否可信，以及收敛结果的随机性有多大。
"""

import math
import statistics
import time
import csv

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseWithCovarianceStamped
from std_srvs.srv import Empty

NS = '/red_standard_robot1'
TRUTH = (6.2426, 0.1603)
OFFSETS = [0.5, 1.0, 2.0]
REPEAT = 3
MAX_UPDATES = 20
INTERVAL = 0.8
OUT_CSV = '/home/drexel/essay_realization/.tmp/amcl_repeat.csv'


class Tester(Node):
    def __init__(self):
        super().__init__('amcl_repeat_tester')
        self.latest = None
        self.pub = self.create_publisher(
            PoseWithCovarianceStamped, f'{NS}/initialpose', 10)
        self.create_subscription(
            PoseWithCovarianceStamped, f'{NS}/amcl_pose', self.cb, 10)
        self.cli = self.create_client(Empty, f'{NS}/request_nomotion_update')
        while not self.cli.wait_for_service(timeout_sec=1.0):
            print('等待服务...')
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
    rclpy.init()
    node = Tester()
    rows = []

    for off in OFFSETS:
        errs = []
        print(f'\n===== 偏移 {off:.1f} m，重复 {REPEAT} 次 =====')
        for r in range(1, REPEAT + 1):
            node.latest = None
            node.set_pose(TRUTH[0] + off, TRUTH[1])
            spin_for(node, 0.8)
            for _ in range(MAX_UPDATES):
                fut = node.cli.call_async(Empty.Request())
                rclpy.spin_until_future_complete(node, fut, timeout_sec=2.0)
                spin_for(node, INTERVAL)

            if node.latest is None:
                print(f'  第 {r} 次 -> 未收到')
                continue
            p = node.latest.pose.pose.position
            cov = node.latest.pose.covariance
            err = math.hypot(p.x - TRUTH[0], p.y - TRUTH[1])
            errs.append(err)
            print(f'  第 {r} 次 -> ({p.x:.3f}, {p.y:.3f})  '
                  f'误差 {err:.3f} m  cov_xy {cov[0] + cov[7]:.4f}')
            rows.append([off, r, round(p.x, 4), round(p.y, 4),
                         round(err, 4), round(cov[0] + cov[7], 4)])

        if len(errs) > 1:
            print(f'  均值 {statistics.mean(errs):.3f} m  '
                  f'标准差 {statistics.stdev(errs):.3f} m  '
                  f'极差 {max(errs) - min(errs):.3f} m')

    with open(OUT_CSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['offset_m', 'run', 'converged_x', 'converged_y',
                    'error_m', 'cov_xy_sum'])
        w.writerows(rows)
    print(f'\nCSV 已写入 {OUT_CSV}')

    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
