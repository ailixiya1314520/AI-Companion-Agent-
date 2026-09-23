#pragma once

#include "CoreMinimal.h"
#include "Engine/DeveloperSettings.h"
#include "LLVTSettings.generated.h"

UCLASS(Config = Game, DefaultConfig, Category = "LLVT")
class OPENLLMVTUBER_API ULLVTSettings : public UDeveloperSettings
{
    GENERATED_BODY()

public:
    ULLVTSettings();

    virtual void PostInitProperties() override;

#if WITH_EDITOR
    virtual void PostEditChangeProperty(FPropertyChangedEvent& PropertyChangedEvent) override;
#endif

    UPROPERTY(Config, EditAnywhere, Category = "Connection",
        Meta = (DisplayName = "Server URL", Tooltip = "WebSocket server URL for AI Companion Agent backend"))
    FString DefaultServerURL;

    UPROPERTY(Config, EditAnywhere, Category = "Connection",
        Meta = (DisplayName = "Auto Reconnect", Tooltip = "Automatically reconnect when connection is lost"))
    bool bAutoReconnect;

    UPROPERTY(Config, EditAnywhere, Category = "Connection",
        Meta = (DisplayName = "Reconnect Interval (seconds)", Tooltip = "Time to wait before attempting to reconnect"))
    float ReconnectInterval;

    UPROPERTY(Config, EditAnywhere, Category = "Connection",
        Meta = (DisplayName = "Connection Timeout (seconds)", Tooltip = "Maximum time to wait for connection"))
    float ConnectionTimeout;

    UPROPERTY(Config, EditAnywhere, Category = "Audio",
        Meta = (DisplayName = "Sample Rate", Tooltip = "Audio sample rate in Hz"))
    int32 AudioSampleRate;

    UPROPERTY(Config, EditAnywhere, Category = "Audio",
        Meta = (DisplayName = "Audio Channels", Tooltip = "Number of audio channels (1 = Mono, 2 = Stereo)"))
    int32 AudioChannels;

    UPROPERTY(Config, EditAnywhere, Category = "Audio",
        Meta = (DisplayName = "Buffer Size", Tooltip = "Audio buffer size in samples"))
    int32 AudioBufferSize;

    UPROPERTY(Config, EditAnywhere, Category = "Live2D",
        Meta = (DisplayName = "Default Model Path", Tooltip = "Default path to Live2D model"))
    FString DefaultModelPath;

    UPROPERTY(Config, EditAnywhere, Category = "Live2D",
        Meta = (DisplayName = "Render Width", Tooltip = "Live2D texture render width"))
    int32 Live2DRenderWidth;

    UPROPERTY(Config, EditAnywhere, Category = "Live2D",
        Meta = (DisplayName = "Render Height", Tooltip = "Live2D texture render height"))
    int32 Live2DRenderHeight;

    UPROPERTY(Config, EditAnywhere, Category = "Live2D",
        Meta = (DisplayName = "Update Rate", Tooltip = "Live2D model update rate in FPS"))
    int32 Live2DUpdateRate;

    UPROPERTY(Config, EditAnywhere, Category = "Debug",
        Meta = (DisplayName = "Enable Logging", Tooltip = "Enable detailed logging for debugging"))
    bool bEnableLogging;

    UPROPERTY(Config, EditAnywhere, Category = "Debug",
        Meta = (DisplayName = "Log Level", Tooltip = "Logging verbosity level"))
    TEnumAsByte<ELogVerbosity::Type> LogVerbosity;

    UPROPERTY(Config, EditAnywhere, Category = "Debug",
        Meta = (DisplayName = "Simulate Latency", Tooltip = "Simulate network latency for testing"))
    bool bSimulateLatency;

    UPROPERTY(Config, EditAnywhere, Category = "Debug",
        Meta = (DisplayName = "Simulated Latency (ms)", Tooltip = "Artificial latency to add in milliseconds"))
    float SimulatedLatencyMs;
};
