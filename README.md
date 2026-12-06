# Project_Display

三个机器人/具身智能方向的实验项目，每个项目含论文与官方代码出处、实验代码与数据、结果图表，README 按小论文体例撰写，数字均可从原始数据重算。

| 项目 | 一句话 | 状态 |
|---|---|---|
| [comm-degraded-mrta](comm-degraded-mrta/) | 通信退化下的多机器人任务分配：官方基准复现 + LLM 分配器 + Oracle 开环基线 | 图表 + 数据 |
| [smart-llm-reproduction](smart-llm-reproduction/) | SMART-LLM 复现与归因：更强的基座为何输给更老的模型 | 图片 + 视频 |
| [ros2-nav-experiment](ros2-nav-experiment/) | AMCL 初始位姿容错窗口实测：容错约 1 米，协方差「自信地错」 | 图表 + 数据 |

## 一览

**comm-degraded-mrta** — 在 CV_MRTA_Benchmark（Lott & Honary）上抽样复现 8 分配器 x 5 通信条件矩阵，接入 MiMo 分配器并新增 Oracle 开环对照。核心发现：丢包伤害全部经协调信息传导（Oracle 五条件逐位相同），协商密集型算法退化最狠（PI +28.8%），LLM 分配器抗退化但延迟高三个数量级。

**smart-llm-reproduction** — 用 MiMo v2.6-pro 跑完 SMART-LLM 官方 36 任务全链路（三阶段规划 + AI2-THOR 仿真），SR=0.32 对照 GPT-4 的 0.71。归因：损失来自 thinking 被禁用与 prompt 工程的 GPT 偏置，不是基座能力。附仿真截图与四类任务代表执行视频。

**ros2-nav-experiment** — ROS2 Humble + Nav2 + Gazebo 链路上的偏差注入实验：容错窗口约 1 米，2 米以上结构性卡死（三次重复 std 仅 0.042 m），AMCL 自报协方差最坏乐观 20 倍。

各项目 README 内含完整的实验设置、结果、口径边界与复现命令。
