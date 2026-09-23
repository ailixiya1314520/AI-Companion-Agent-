#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameInstanceSubsystem.h"
#include "WebSocket/LLVTWebSocketClient.h"
#include "Core/LLVTSettings.h"
#include "Core/LLVTTypes.h"
#include "LLVTSubsystem.generated.h"

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTConnectedDelegate, bool, bSuccess);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTDisconnectedDelegate, const FString&, Reason);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FLLVTMessageDelegate, const FString&, Type, const FString&, Content);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTUserSpeechDelegate, const FString&, Text);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTResponseDelegate, const FString&, Response);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FLLVTExpressionDelegate, const FString&, Expression, float, Intensity);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTErrorDelegate, const FString&, Error);

UCLASS()
class OPENLLMVTUBER_API ULLVTSubsystem : public UGameInstanceSubsystem, public FTickableGameObject
{
    GENERATED_BODY()

public:
    virtual void Initialize(FSubsystemCollectionBase& Collection) override;
    virtual void Deinitialize() override;
    virtual bool ShouldCreateSubsystemInInstances() const override { return true; }

    virtual void Tick(float DeltaTime) override;
    virtual bool IsTickable() const override { return !IsTemplate(); }
    virtual TStatId GetStatId() const override { RETURN_QUICK_DECLARE_CYCLE_STAT(ULLVTSubsystem, STATGROUP_Tickables); }

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Connect", Tooltip = "Connect to AI Companion Agent backend server"))
    void Connect(const FString& ServerURL = TEXT("ws://localhost:12393/client-ws"));

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Disconnect", Tooltip = "Disconnect from server"))
    void Disconnect();

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Send Text", Tooltip = "Send text input to AI"))
    void SendText(const FString& Text);

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Send Audio", Tooltip = "Send audio data for speech recognition"))
    void SendAudio(const TArray<float>& AudioData);

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Send Audio End", Tooltip = "Indicate audio input is complete"))
    void SendAudioEnd();

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Interrupt", Tooltip = "Interrupt current AI operation"))
    void Interrupt();

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Start Voice", Tooltip = "Start voice conversation mode"))
    void StartVoice();

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Stop Voice", Tooltip = "Stop voice conversation mode"))
    void StopVoice();

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Is Connected", Tooltip = "Check connection status"))
    bool IsConnected() const;

    UFUNCTION(BlueprintCallable, Category = "LLVT",
        Meta = (DisplayName = "Get Settings", Tooltip = "Get plugin settings"))
    ULLVTSettings* GetSettings() const { return Settings; }

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTConnectedDelegate OnConnected;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTDisconnectedDelegate OnDisconnected;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTMessageDelegate OnMessage;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTUserSpeechDelegate OnUserSpeech;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTResponseDelegate OnResponse;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTExpressionDelegate OnExpression;

    UPROPERTY(BlueprintAssignable, Category = "LLVT")
    FLLVTErrorDelegate OnError;

protected:
    UPROPERTY()
    ULLVTWebSocketClient* WebSocketClient;

    UPROPERTY()
    ULLVTSettings* Settings;

    bool bIsRecording;
    ELLVTConnectionState ConnectionState;

    void OnWebSocketConnected(bool bSuccess);
    void OnWebSocketDisconnected(const FString& Reason);
    void OnWebSocketMessage(const FString& Message);
    void OnWebSocketError(bool bSuccess, const FString& Error);

    void ProcessMessage(const FString& Message);
    void HandleUserSpeech(const FString& Text);
    void HandleLLMResponse(const FString& Response);
    void HandleExpression(const FString& Expression);
    void HandleControl(const FString& Control);
    void HandleAudio(const FString& AudioURL, const FString& Text);

    void Reconnect();
    FTimerHandle ReconnectTimerHandle;
};
