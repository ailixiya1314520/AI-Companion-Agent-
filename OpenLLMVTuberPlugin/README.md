# OpenLLMVTuber Plugin for Unreal Engine 5.7

## 插件简介

OpenLLMVTuber 是 AI Companion Agent 项目的 Unreal Engine 5.7 集成插件，提供与 AI Companion Agent 后端的 WebSocket 通信、音频处理和 Live2D 模型控制功能。

## 功能特性

- WebSocket 客户端实现，支持与后端服务器通信
- 音频录制和播放功能
- Live2D 模型控制接口
- Blueprint 支持，可在蓝图中直接使用
- 完整的日志和调试支持
- 自动重连机制

## 文件结构

```
OpenLLMVTuberPlugin/
├── OpenLLMVTuber.uplugin           # 插件描述文件
├── Config/
│   └── DefaultLLVTSettings.ini     # 默认配置文件
├── Resources/
│   └── Icon128.png                 # 插件图标
└── Source/
    └── OpenLLMVTuber/
        ├── OpenLLMVTuber.Build.cs  # 构建配置
        ├── Public/
        │   ├── OpenLLMVTuberModule.h
        │   ├── Core/
        │   │   ├── LLVTSettings.h
        │   │   ├── LLVTSubsystem.h
        │   │   └── LLVTTypes.h
        │   ├── WebSocket/
        │   │   └── LLVTWebSocketClient.h
        │   ├── Audio/
        │   │   └── LLVTAudioManager.h
        │   └── Live2D/
        │       └── LLVTLive2DController.h
        └── Private/
            ├── OpenLLMVTuberModule.cpp
            ├── Core/
            │   ├── LLVTSettings.cpp
            │   └── LLVTSubsystem.cpp
            ├── WebSocket/
            │   └── LLVTWebSocketClient.cpp
            ├── Audio/
            │   └── LLVTAudioManager.cpp
            └── Live2D/
                └── LLVTLive2DController.cpp
```

## 部署步骤

### 方式一：复制到项目

1. 复制整个 `OpenLLMVTuberPlugin` 文件夹到你的 UE5.7 项目的 `Plugins` 目录下

2. 修改你的 `.uproject` 文件，添加插件依赖：

```json
{
    "Plugins": [
        {
            "Name": "OpenLLMVTuber",
            "Enabled": true
        }
    ]
}
```

3. 生成项目文件

4. 编译项目

### 方式二：安装为引擎插件

1. 复制整个 `OpenLLMVTuberPlugin` 文件夹到 UE5.7 引擎的 `Plugins` 目录

2. 路径示例：
   - Windows: `C:\Program Files\Epic Games\UE_5.7\Engine\Plugins\OpenLLMVTuberPlugin`
   - 自定义引擎: `[EnginePath]\Engine\Plugins\OpenLLMVTuberPlugin`

## 使用方法

### 在 Blueprint 中使用

1. 获取子系统实例

```
Event BeginPlay
    → Get Game Instance
    → Get Subsystem of Class LLVTSubsystem
    → Store in variable "LLVTSubsystem"
```

2. 连接到服务器

```
LLVTSubsystem.Connect("ws://localhost:12393/client-ws")
```

3. 监听事件

```
LLVTSubsystem.OnConnected → Event
LLVTSubsystem.OnDisconnected → Event
LLVTSubsystem.OnResponse → Event
```

### 在 C++ 中使用

```cpp
#include "Core/LLVTSubsystem.h"

void AMyActor::ConnectToLLVT()
{
    if (UGameInstance* GameInstance = GetGameInstance())
    {
        ULLVTSubsystem* LLVTSubsystem = GameInstance->GetSubsystem<ULLVTSubsystem>();

        if (LLVTSubsystem)
        {
            LLVTSubsystem->OnConnected.AddDynamic(this, &AMyActor::OnLLVTConnected);
            LLVTSubsystem->OnResponse.AddDynamic(this, &AMyActor::OnLLVTResponse);
            LLVTSubsystem->Connect();
        }
    }
}
```

## 配置说明

### 连接配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| DefaultServerURL | ws://localhost:12393/client-ws | 服务器地址 |
| bAutoReconnect | true | 自动重连 |
| ReconnectInterval | 5.0 | 重连间隔(秒) |
| ConnectionTimeout | 30.0 | 连接超时(秒) |

### 音频配置

| 参数 | 默认值 | 说明 |
|------|--------|------|
| AudioSampleRate | 16000 | 采样率(Hz) |
| AudioChannels | 1 | 声道数 |
| AudioBufferSize | 1024 | 缓冲区大小 |

### 日志配置

在 `DefaultEngine.ini` 中启用详细日志：

```ini
[Core.Log]
LogTemp=Log
LogLLVT=Verbose
```

## 消息类型

### 发送消息

- `text-input` - 发送文本
- `mic-audio-data` - 发送音频数据
- `mic-audio-end` - 音频结束
- `interrupt-signal` - 中断信号

### 接收消息

- `user_speech` - 用户语音识别结果
- `llm_response` - AI 响应
- `expression` - 表情控制
- `audio` - 音频播放

## 常见问题

### Q: 编译失败，提示模块未找到

A: 确保已启用 WebSockets 插件。在 `.uproject` 中添加：

```json
{
    "Plugins": [
        {
            "Name": "WebSockets",
            "Enabled": true
        }
    ]
}
```

### Q: 连接失败

A: 检查以下几点：
1. 后端服务器是否启动
2. 防火墙是否允许连接
3. URL 是否正确

### Q: 音频无法录制

A: 确保在 `Project Settings > Privacy` 中启用了麦克风权限

## 开发测试

1. 启动测试服务器：

```bash
cd e:\AI Companion Agent
pip install websockets
python test_websocket_server.py
```

2. 在 UE 中连接到 `ws://localhost:12393/client-ws`

3. 观察输出日志

## 许可

继承 AI Companion Agent 项目许可

## 版本历史

- 1.0.0 - 初始版本，支持 UE5.7
