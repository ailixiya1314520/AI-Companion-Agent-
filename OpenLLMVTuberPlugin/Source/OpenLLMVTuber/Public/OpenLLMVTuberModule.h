#pragma once

#include "Modules/ModuleManager.h"

class FOpenLLMVTuberModule : public IModuleInterface
{
public:
    virtual void StartupModule() override;
    virtual void ShutdownModule() override;

private:
    void InitializeLogging();
    void RegisterSettings();
    void UnregisterSettings();
};

class FOpenLLMVTuberModule : public IModuleInterface
{
public:
    virtual void StartupModule() override;
    virtual void ShutdownModule() override;

private:
    void InitializeLogging();
    void RegisterSettings();
    void UnregisterSettings();
};
