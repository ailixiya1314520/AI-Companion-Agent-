#pragma once

#include "CoreMinimal.h"
#include "UObject/NoExportTypes.h"
#include "LLVTLive2DController.generated.h"

UCLASS(BlueprintType, Blueprintable)
class OPENLLMVTUBER_API ULLVTLive2DController : public UObject
{
    GENERATED_BODY()

public:
    ULLVTLive2DController();

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Load Model", Tooltip = "Load a Live2D model from path"))
    bool LoadModel(const FString& ModelPath);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Set Expression", Tooltip = "Set facial expression"))
    void SetExpression(const FString& ExpressionName);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Play Motion", Tooltip = "Play a motion/animation"))
    void PlayMotion(const FString& MotionName);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Set Parameter", Tooltip = "Set a model parameter value"))
    void SetParameter(const FString& ParameterName, float Value);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Get Parameter", Tooltip = "Get a model parameter value"))
    float GetParameter(const FString& ParameterName) const;

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Update", Tooltip = "Update model state (call each frame)"))
    void Update(float DeltaTime);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Render to Texture", Tooltip = "Render model to texture"))
    UTexture2D* RenderToTexture(int32 Width = 512, int32 Height = 512);

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Is Model Loaded", Tooltip = "Check if model is loaded"))
    bool IsModelLoaded() const { return bModelLoaded; }

    UFUNCTION(BlueprintCallable, Category = "LLVT|Live2D",
        Meta = (DisplayName = "Reset", Tooltip = "Reset model to default state"))
    void Reset();

protected:
    UPROPERTY()
    bool bModelLoaded;

    UPROPERTY()
    FString CurrentModelPath;

    UPROPERTY()
    TMap<FString, float> ParameterValues;

    UPROPERTY()
    FString CurrentExpression;

    UPROPERTY()
    FString CurrentMotion;

private:
    void* NativeModelPtr;

    void InitializeRenderer();
    void CleanupModel();
};
