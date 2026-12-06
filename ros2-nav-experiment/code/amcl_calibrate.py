#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AMCL 基准校准：发一次初始位姿 (0,0)，强制重采样 N 次，输出收敛位姿。
这个收敛值就是本轮实验的真值基准。"""

import math
import sys
import time

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PoseWithCovarianceStamped
from std_srvs.srv import Empty

NS = '/red_standard_robot1'
N_UPDATES = int(sys.argv[1]) if len(sys.argv) > 1 else 20


class Cal(Node):
    def __init__(self):
        super().__init__('amcl_calibrator')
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
    rclpy.init()
    node = Cal()
    print('发初始位姿 (0,0) ...')
    node.set_pose(0.0, 0.0)
    spin_for(node, 1.0)

    for i in range(1, N_UPDATES + 1):
        fut = node.cli.call_async(Empty.Request())
        rclpy.spin_until_future_complete(node, fut, timeout_sec=2.0)
        spin_for(node, 0.6)
        if node.latest is not None and i % 5 == 0:
            p = node.latest.pose.pose.position
            print(f'  {i} 次更新后: ({p.x:.4f}, {p.y:.4f})')

    if node.latest is None:
        print('未收到 amcl_pose')
    else:
        p = node.latest.pose.pose.position
        cov = node.latest.pose.covariance
        print(f'\n收敛位姿: ({p.x:.4f}, {p.y:.4f})')
        print(f'协方差 cov_x+cov_y: {cov[0] + cov[7]:.4f}')
        print(f'\n把这两个数作为真值传入正式脚本:')
        print(f'  PYTHONUTF8=1 python3 amcl_tolerance_test.py {p.x:.4f} {p.y:.4f} out.csv')

    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
