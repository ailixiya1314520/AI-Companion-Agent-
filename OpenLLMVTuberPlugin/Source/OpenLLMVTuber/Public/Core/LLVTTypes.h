#pragma once

#include "CoreMinimal.h"
#include "LLVTTypes.generated.h"

USTRUCT(BlueprintType)
struct FLLVTMessage
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Message")
    FString Type;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Message")
    FString Content;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Message")
    TMap<FString, FString> Metadata;
};

USTRUCT(BlueprintType)
struct FLLVTCharacterConfig
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Config")
    FString CharacterName;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Config")
    FString ConfigPath;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Config")
    TMap<FString, int32> EmotionMap;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Config")
    TMap<FString, FString> MotionMap;
};

USTRUCT(BlueprintType)
struct FLLVTConnectionInfo
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Connection")
    FString ServerURL;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Connection")
    bool bIsConnected;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Connection")
    FDateTime LastConnectedTime;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Connection")
    int32 ReconnectAttempts;
};

USTRUCT(BlueprintType)
struct FLLVTAudioData
{
    GENERATED_BODY()

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Audio")
    TArray<float> Samples;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Audio")
    int32 SampleRate;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Audio")
    int32 NumChannels;

    UPROPERTY(BlueprintReadWrite, Category = "LLVT|Audio")
    float Duration;
};

UENUM(BlueprintType)
enum class ELLVTConnectionState : uint8
{
    Disconnected,
    Connecting,
    Connected,
    Reconnecting,
    Error
};

UENUM(BlueprintType)
enum class ELLVTMessageType : uint8
{
    TextInput,
    MicAudioData,
    MicAudioEnd,
    InterruptSignal,
    FetchConfigs,
    SwitchConfig,
    FetchHistoryList,
    AISpeakSignal,
    UserSpeech,
    LLMResponse,
    DisplayText,
    Expression,
    Audio,
    Control,
    BackendSynthComplete
};
