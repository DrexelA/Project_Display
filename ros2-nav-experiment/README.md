# AMCL 初始位姿容错窗口实测：定位系统「自信地错」的量化证据

在 ROS2 Humble + Nav2 + Gazebo 仿真链路上做偏差注入实验：给 AMCL 一个错误的初始位姿，测量它能否收敛回真值，以及自报协方差与实际误差的偏差。结论两条——**容错窗口约 1 米，2 米以上结构性卡死**；**AMCL 的置信度系统性乐观，最坏 20 倍**。第二条对实车部署比第一条更要命：定位面板绿灯不代表车没跑偏。

## 背景与出处

AMCL（自适应蒙特卡洛定位）是 ROS2 Nav2 导航栈的默认定位模块，源自 Markov Localization 系列工作（Fox et al.），用粒子滤波把激光扫描与先验地图匹配来估计机器人位姿。

- 算法实现：[ros-navigation/navigation2](https://github.com/ros-navigation/navigation2)（Apache-2.0，Nav2 团队，维护人 Steve Macenski）；AMCL 为其中 `nav2_amcl` 包，经 ROS2 Humble 官方发行包安装
- 仿真环境：[pb2025_sentry_nav](https://github.com/SMBU-PolarBear-Robotics-Team/pb2025_sentry_nav)（Apache-2.0，SMBU 北极熊机器人战队，rmuc2025 场地 + Ignition Gazebo）——实验在该开源环境上进行，使用其场地与传感器链路
- 本仓库贡献：偏差注入实验脚本、容错窗口测量数据、协方差校准分析（[`code/`](code/)、[`data/`](data/)）

![AMCL 定位链路](screenshots/amcl-nav-rviz-hd.png)

## 运行链路证据

全栈运行时的关键节点截图，按数据流向排列（Gazebo 传感器桥接 → Point-LIO 建图 → AMCL 定位 → Nav2 激活）：

![Gazebo 传感器桥接](screenshots/gazebo-sensor-bridge-log.jpg)

*ros_gz_bridge 创建 mid360 点云/IMU、rplidar A2 扫描、工业相机图像的 GZ→ROS 桥接*

![Point-LIO 建图与 AMCL 初始化](screenshots/pointlio-mapping-amcl-init.jpg)

*Point-LIO IMU 初始化完成，加载 583×324 先验地图，AMCL 创建激光对象*

![AMCL 位姿话题](screenshots/amcl-pose-topic-echo.png)

*`/red_standard_robot1/amcl_pose` 话题验证（frame: map）；FastDDS 需 `UDPv4` 传输规避 SHM 残留导致的收数失败*

![Nav2 全局代价地图](screenshots/nav2-global-costmap-active.jpg)

*Navigation 2 与 Localization 双 active，全局代价地图与膨胀层完整渲染*

![局部代价地图与点云](screenshots/costmap-inflation-pointcloud.png)

*局部代价地图膨胀层与实时障碍点云*

![rmuc2025 场地全景](screenshots/gazebo-rmuc2025-field-overview.jpg)

*Gazebo rmuc2025 场地全景，red_standard_robot1 标准机器人*

## 实验设置

测量流程（[`code/amcl_tolerance_test.py`](code/amcl_tolerance_test.py)）：

1. Gazebo `pose/info` 读取真值，换算到 map 系；
2. 向 `/initialpose` 注入带偏移的错误初始位姿（偏移档位 0.5 / 1 / 2 / 3 / 5 m）；
3. 静止状态下 AMCL 不自更新（`update_min_d: 0.25`），调用 `request_nomotion_update` 强制重采样，至多 30 次；
4. 记录收敛后的 `amcl_pose` 与协方差，误差 = 二维欧氏距离，报告 1σ = sqrt(cov_xx + cov_yy)。

两轮独立扫描（不同起点）+ 3 次重复（0.5 / 1 / 2 m 档）。全部参数见 [`code/amcl_params.yaml`](code/amcl_params.yaml)。

## 结果

### 1. 容错窗口约 1 米

![容错窗口](figures/fig1_tolerance_window.png)

偏移不超过 1 m 时误差收敛到 0.17-0.29 m 量级；2 m 以上误差逼近注入偏移本身（y=x 参照线）——等于没救回来。两轮对照六档中五档吻合；3 m 档两轮相差一倍（1.69 vs 3.38），原因是起点不同导致局部最优落点随场地结构变化。**跨两轮稳定成立的只有这两条：1 米内能救回，2 米以上救不回。**

### 2. 2 米档是结构性卡死

![重复性](figures/fig3_repeatability.png)

2 m 档三次重复的标准差仅 0.042 m，比 1 m 档（0.112 m）还小——失败比成功更稳定。这不是随机失手，是每次都掉进同一个局部最优陷阱：粒子云没有覆盖到真值时，重采样选不出正确答案。

### 3. 协方差「自信地错」

![协方差校准](figures/fig2_covariance_calibration.png)

横轴 AMCL 自报 1σ，纵轴实际误差。第二轮 5 m 档：自报 1σ=0.24 m，实际偏 5.01 m，**乐观约 20 倍**；0.5 m 档自报 9 cm、实际 18 cm。粒子退化时协方差衡量的是「粒子们有多一致」，不是「离真值多近」——一群粒子可以在错误位置抱团并给出极低协方差。实车上的表现：定位面板高置信度，车贴墙跑。

## 口径与局限

- Gazebo 仿真，非物理实测；场地为 rmuc2025 开源地图。
- 机器人全程静止，测的是纯激光匹配的拉回能力（无里程计递推）；实车边走边定位的容错窗口会更宽。
- 1σ = sqrt(cov_xx + cov_yy)，与误差同量纲的合成口径；更严格的校准检验是 z-score/NEES，本文比值口径用于量级直观。
- 3 m 档两轮不一致已如实保留，不外推为普适曲线。

## 目录结构

```
code/          实验脚本（注入、标定、重复性、探针）+ AMCL 参数
data/          两轮容错扫描 + 重复性实验 CSV
figures/       容错窗口 / 协方差校准 / 重复性 三张图
screenshots/   RViz 与仿真环境截图（导航成功、先验地图加载等）
```

## 复现

```bash
# ROS2 Humble + Ignition Gazebo 环境，先启动 pb2025_sentry_nav 仿真与 AMCL 定位链路
python3 code/amcl_tolerance_test.py   # 注入偏移并记录收敛（真值/输出路径见脚本内常量）
python3 code/amcl_repeat_test.py      # 0.5/1/2 m 各重复 3 次
```

图表由 CSV 重画（[`figures/`](figures/) 三图均可从 [`data/`](data/) 复现）。

## 引用

```bibtex
@article{fox1999markov,
  title   = {Markov Localization: A Probabilistic Framework for Mobile Robot Localization and Navigation},
  author  = {Fox, Dieter and Burgard, Wolfram and Dellaert, Frank and Thrun, Sebastian},
  journal = {IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS)},
  year    = {1999}
}
```
