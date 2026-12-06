#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""激光扫描链路退化中继

订阅 /red_standard_robot1/obstacle_scan，
按指定延迟和丢包率处理后，
发布到 /red_standard_robot1/obstacle_scan_degraded。

用途：在不改动 DDS 网络层的前提下，精确注入单条传感器链路的
时延与丢包，观察 AMCL 定位与 Nav2 导航性能的退化。

注意：这是单链路退化注入，不是无线信道实测，也不是整个 DDS 网络的退化。
"""

import random
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

SRC = '/red_standard_robot1/obstacle_scan'
DST = '/red_standard_robot1/obstacle_scan_degraded'


class Relay(Node):
    def __init__(self, delay_ms, loss_rate):
        super().__init__('scan_relay')
        self.delay = delay_ms / 1000.0
        self.loss = loss_rate
        self.queue = []
        self.n_in = 0
        self.n_out = 0

        self.sub = self.create_subscription(
            LaserScan, SRC, self.on_scan, qos_profile_sensor_data)
        self.pub = self.create_publisher(
            LaserScan, DST, qos_profile_sensor_data)
        self.timer = self.create_timer(0.005, self.flush)

        self.get_logger().info(
            f'中继启动 delay={delay_ms} ms loss={loss_rate:.0%} '
            f'{SRC} -> {DST}')

    def on_scan(self, msg):
        self.n_in += 1
        if self.loss > 0.0 and random.random() < self.loss:
            return
        self.queue.append((time.monotonic() + self.delay, msg))

    def flush(self):
        now = time.monotonic()
        while self.queue and self.queue[0][0] <= now:
            _, msg = self.queue.pop(0)
            self.pub.publish(msg)
            self.n_out += 1


def main():
    delay_ms = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    loss_rate = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0

    rclpy.init()
    node = Relay(delay_ms, loss_rate)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.get_logger().info(
            f'收到 {node.n_in} 帧，转发 {node.n_out} 帧')
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
