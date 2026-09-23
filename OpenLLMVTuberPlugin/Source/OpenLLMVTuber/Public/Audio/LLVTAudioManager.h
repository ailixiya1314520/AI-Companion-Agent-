#pragma once

#include "CoreMinimal.h"
#include "Sound/SoundWave.h"
#include "LLVTAudioManager.generated.h"

UCLASS(BlueprintType, Blueprintable)
class OPENLLMVTUBER_API ULLVTAudioManager : public UObject
{
    GENERATED_BODY()

public:
    ULLVTAudioManager();

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Start Recording", Tooltip = "Start capturing audio from microphone"))
    void StartRecording();

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Stop Recording", Tooltip = "Stop capturing audio and return samples"))
    TArray<float> StopRecording();

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Play Audio from URL", Tooltip = "Download and play audio from URL"))
    void PlayAudioFromURL(const FString& AudioURL);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Play Audio from Data", Tooltip = "Play audio from sample data"))
    void PlayAudioFromData(const TArray<float>& AudioData);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Stop Playback", Tooltip = "Stop current audio playback"))
    void StopPlayback();

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Is Recording", Tooltip = "Check if currently recording"))
    bool IsRecording() const { return bIsRecording; }

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Is Playing", Tooltip = "Check if audio is playing"))
    bool IsPlaying() const { return bIsPlaying; }

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Get Sample Rate", Tooltip = "Get current audio sample rate"))
    int32 GetSampleRate() const { return SampleRate; }

    UFUNCTION(BlueprintCallable, Category = "LLVT|Audio",
        Meta = (DisplayName = "Set Sample Rate", Tooltip = "Set audio sample rate"))
    void SetSampleRate(int32 NewSampleRate);

protected:
    UPROPERTY()
    int32 SampleRate;

    UPROPERTY()
    int32 NumChannels;

    UPROPERTY()
    bool bIsRecording;

    UPROPERTY()
    bool bIsPlaying;

    TArray<float> RecordedBuffer;

private:
    void* AudioCaptureComponent;

    TArray<float> ConvertTo16kHz(const TArray<float>& InputData);
    USoundWave* CreateSoundWaveFromData(const TArray<float>& AudioData);
};
