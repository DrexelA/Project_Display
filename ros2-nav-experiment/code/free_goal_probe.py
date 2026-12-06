#!/usr/bin/env python3
# 一次性诊断脚本：在 global_costmap 上寻找机器人附近的空闲可通行目标点
import math
import sys

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, DurabilityPolicy, ReliabilityPolicy
from nav_msgs.msg import OccupancyGrid


class Probe(Node):
    def __init__(self):
        super().__init__('free_goal_probe')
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

        def cost_at_index(col, row):
            return data[row * w + col]

        def to_index(x, y):
            return int((x - ox) / res), int((y - oy) / res)

        def to_world(col, row):
            return ox + col * res, oy + row * res

        rx, ry = 0.0, 0.0
        rcol, rrow = to_index(rx, ry)
        print('robot cell cost=%d, map range x[%.2f,%.2f] y[%.2f,%.2f]'
              % (cost_at_index(rcol, rrow), ox, ox + w * res, oy, oy + h * res))

        # 在环带上采样：要求该格 cost==0，且 3x3 邻域全部 cost==0（避免紧贴墙）
        candidates = []
        step = 2  # 0.1 m 采样间隔
        for row in range(3, h - 3, step):
            for col in range(3, w - 3, step):
                if cost_at_index(col, row) != 0:
                    continue
                ok = True
                for dr in (-2, -1, 0, 1, 2):
                    for dc in (-2, -1, 0, 1, 2):
                        if cost_at_index(col + dc, row + dr) != 0:
                            ok = False
                            break
                    if not ok:
                        break
                if not ok:
                    continue
                x, y = to_world(col, row)
                d = math.hypot(x - rx, y - ry)
                if 2.0 <= d <= 4.5:
                    candidates.append((d, x, y))

        candidates.sort(key=lambda t: abs(t[0] - 3.0))
        print('candidates within 2.0-4.5 m: %d' % len(candidates))
        for d, x, y in candidates[:8]:
            print('  (%.2f, %.2f)  dist=%.2f' % (x, y, d))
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
