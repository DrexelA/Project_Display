#!/usr/bin/env python3
# 一次性诊断脚本：查询 global_costmap 上指定坐标的代价
import sys
from collections import Counter

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from nav_msgs.msg import OccupancyGrid


class Probe(Node):
    def __init__(self):
        super().__init__('costmap_probe')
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

        print('figures: %dx%d res=%.3f origin=(%.2f, %.2f)' % (w, h, res, ox, oy))

        def cost_at(x, y):
            col = int((x - ox) / res)
            row = int((y - oy) / res)
            if 0 <= col < w and 0 <= row < h:
                return data[row * w + col]
            return 'OUT_OF_BOUNDS'

        for x, y, name in [(0.1, 0.1, 'robot'), (3.0, 6.0, 'goal'), (2.0, 2.0, 'old_goal')]:
            print('  %-9s (%5.2f, %5.2f) -> cost %s' % (name, x, y, cost_at(x, y)))

        c = Counter(data)
        known = sum(v for k, v in c.items() if k >= 0)
        total = len(data)
        print('  unknown ratio: %.1f%%' % ((total - known) / total * 100.0))
        print('  top values: %s' % c.most_common(6))
        print('  occupied(100) count: %d' % c.get(100, 0))
        self.done = True


def main():
    rclpy.init()
    n = Probe()
    ticks = 0
    while not n.done and ticks < 40:
        rclpy.spin_once(n, timeout_sec=0.5)
        ticks += 1
    if not n.done:
        print('timeout: 没收到 global_costmap 数据')
        n.destroy_node()
        rclpy.shutdown()
        sys.exit(1)
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
