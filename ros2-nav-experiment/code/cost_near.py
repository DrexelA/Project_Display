#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""机器人周围代价地图探针

输出机器人当前位置周围 ±0.6 米的代价矩阵，
以及指定目标点的代价，用于判断规划失败是否由起点膨胀导致。
"""

import sys

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from nav_msgs.msg import OccupancyGrid

ROBOT = (-1.21, 3.21)
GOALS = [(3.10, -7.73), (9.27, -0.89), (6.31, -0.40)]


class Probe(Node):
    def __init__(self):
        super().__init__('cost_near_probe')
        qos = QoSProfile(
            depth=1,
            reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.sub = self.create_subscription(
            OccupancyGrid,
            '/red_standard_robot1/global_costmap/costmap',
            self.cb, qos)
        self.done = False

    def cb(self, msg):
        info = msg.info
        res = info.resolution
        ox = info.origin.position.x
        oy = info.origin.position.y
        w, h = info.width, info.height
        data = list(msg.data)

        def cost_at(x, y):
            col = int((x - ox) / res)
            row = int((y - oy) / res)
            if 0 <= col < w and 0 <= row < h:
                return data[row * w + col]
            return None

        print(f'costmap {w}x{h} res={res} origin=({ox:.2f},{oy:.2f})')
        print(f'robot {ROBOT} cost={cost_at(*ROBOT)}')
        for g in GOALS:
            print(f'goal {g} cost={cost_at(*g)}')

        print('\n机器人周围 +/-0.6 m 代价矩阵（行 y 由高到低）:')
        step = 0.1
        rows = []
        for dy in [0.6, 0.4, 0.2, 0.0, -0.2, -0.4, -0.6]:
            line = []
            for dx in [-0.6, -0.4, -0.2, 0.0, 0.2, 0.4, 0.6]:
                c = cost_at(ROBOT[0] + dx, ROBOT[1] + dy)
                line.append('%4s' % ('NA' if c is None else c))
            rows.append('  y%+.1f: %s' % (dy, ' '.join(line)))
        print('\n'.join(rows))
        print('  x:  -0.6 -0.4 -0.2  0.0 +0.2 +0.4 +0.6')

        self.done = True


def main():
    rclpy.init()
    n = Probe()
    ticks = 0
    while not n.done and ticks < 40:
        rclpy.spin_once(n, timeout_sec=0.5)
        ticks += 1
    if not n.done:
        print('timeout')
        n.destroy_node()
        rclpy.shutdown()
        sys.exit(1)
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
