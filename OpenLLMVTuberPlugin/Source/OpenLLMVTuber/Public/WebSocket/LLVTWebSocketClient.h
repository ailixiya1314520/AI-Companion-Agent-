#pragma once

#include "CoreMinimal.h"
#include "IWebSocket.h"
#include "LLVTWebSocketClient.generated.h"

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTOnConnectedDelegate, bool, bSuccess);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTOnDisconnectedDelegate, const FString&, Reason);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FLLVTOnMessageReceivedDelegate, const FString&, Message);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FLLVTOnErrorDelegate, bool, bSuccess, const FString&, ErrorMessage);

UCLASS(BlueprintType, Blueprintable)
class OPENLLMVTUBER_API ULLVTWebSocketClient : public UObject
{
    GENERATED_BODY()

public:
    ULLVTWebSocketClient();

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Connect to Server", Tooltip = "Establish connection to AI Companion Agent backend"))
    void Connect(const FString& ServerURL);

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Disconnect", Tooltip = "Close the WebSocket connection"))
    void Disconnect();

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Send Message", Tooltip = "Send a JSON message to the server"))
    void SendMessage(const FString& Message);

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Send Text Input", Tooltip = "Send a text input message"))
    void SendTextInput(const FString& Text);

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Send Audio Data", Tooltip = "Send audio sample data"))
    void SendAudioData(const TArray<float>& AudioData);

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Send Audio End", Tooltip = "Indicate end of audio input"))
    void SendAudioEnd();

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Send Interrupt", Tooltip = "Send interrupt signal to stop current operation"))
    void SendInterrupt();

    UFUNCTION(BlueprintCallable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "Is Connected", Tooltip = "Check if WebSocket is connected"))
    bool IsConnected() const;

    UPROPERTY(BlueprintAssignable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "On Connected"))
    FLLVTOnConnectedDelegate OnConnected;

    UPROPERTY(BlueprintAssignable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "On Disconnected"))
    FLLVTOnDisconnectedDelegate OnDisconnected;

    UPROPERTY(BlueprintAssignable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "On Message Received"))
    FLLVTOnMessageReceivedDelegate OnMessageReceived;

    UPROPERTY(BlueprintAssignable, Category = "LLVT|WebSocket",
        Meta = (DisplayName = "On Error"))
    FLLVTOnErrorDelegate OnError;

protected:
    UPROPERTY()
    FString CurrentServerURL;

private:
    TSharedPtr<IWebSocket> WebSocket;
    bool bIsConnecting;
    int32 ConnectionAttempts;

    void SetupDelegates();
    void OnConnected();
    void OnConnectionError(const FString& Error);
    void OnClosed(int32 StatusCode, const FString& Reason, bool bWasClean);
    void OnMessage(const FString& Message);
    void OnRawMessage(const TArray<uint8>& Data, int32 Size, const FString& MessageType);

    void LogDebug(const FString& Message);
    void LogError(const FString& Message);
};
