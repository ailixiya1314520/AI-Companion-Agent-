using UnrealBuildTool;

public class OpenLLMVTuber : ModuleRules
{
    public OpenLLMVTuber(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;

        PublicDependencyModuleNames.AddRange(new string[] {
            "Core",
            "CoreUObject",
            "Engine",
            "InputCore",
            "Json",
            "JsonUtilities",
            "WebSockets",
            "HTTP",
            "AudioMixer",
            "AudioCapture",
            "MediaAssets",
            "UMG",
            "Slate",
            "SlateCore",
            "ApplicationCore"
        });

        PrivateDependencyModuleNames.AddRange(new string[] {
            "RenderCore",
            "RHI",
            "CoreUObject",
            "Engine"
        });

        if (Target.Version >= new System.Version(5, 7))
        {
            CppStandard = CppStandardVersion.Cpp17;
            PublicDefinitions.Add("UE_VERSION_5_7_OR_LATER=1");
        }

        bEnableExceptions = false;
        bUseRTTI = false;
        bUsesPIE = true;
    }
}
