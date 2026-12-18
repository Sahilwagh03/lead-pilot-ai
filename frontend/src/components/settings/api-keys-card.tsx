"use client";

import { useState } from "react";
import { Loader2, Trash2 } from "lucide-react";
import { ProviderLogo } from "@/components/settings/provider-logo";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  useDeleteOrgApiKey,
  useOrgApiKeys,
  useSaveOrgApiKey,
  useTestOrgApiKey,
  type OrgApiKeyStatus,
} from "@/hooks/use-api-keys";

const AI_PROVIDER_SET = new Set(["gemini", "anthropic", "openai", "openai_compatible"]);

const MODEL_PLACEHOLDERS: Record<string, string> = {
  gemini: "e.g. gemini-2.5-flash",
  anthropic: "e.g. claude-sonnet-4-5-20250929",
  openai: "e.g. gpt-4o-mini",
  openai_compatible: "e.g. llama-3.3-70b-versatile",
};

function ProviderKeyRow({ item }: { item: OrgApiKeyStatus }) {
  const saveKey = useSaveOrgApiKey();
  const deleteKey = useDeleteOrgApiKey();
  const testKey = useTestOrgApiKey();

  const isAiProvider = AI_PROVIDER_SET.has(item.provider);
  const isActiveDefault = Boolean(item.metadata?.is_default_ai);
  const savedModel = typeof item.metadata?.model_name === "string" ? item.metadata.model_name : "";
  const savedBaseUrl = typeof item.metadata?.base_url === "string" ? item.metadata.base_url : "";

  const [apiKeyInput, setApiKeyInput] = useState("");
  const [modelName, setModelName] = useState(savedModel);
  const [baseUrl, setBaseUrl] = useState(savedBaseUrl);
  const [setAsDefault, setSetAsDefault] = useState(isActiveDefault);

  const isBusy = saveKey.isPending || deleteKey.isPending || testKey.isPending;
  const hasMetadataChanges =
    item.configured &&
    (modelName.trim() !== savedModel.trim() ||
      baseUrl.trim() !== savedBaseUrl.trim() ||
      (isAiProvider && setAsDefault !== isActiveDefault));
  const canSave = Boolean(apiKeyInput.trim()) || hasMetadataChanges;

  const handleSave = async () => {
    if (!canSave) return;
    const metadata: Record<string, unknown> = {};
    if (isAiProvider) {
      if (modelName.trim()) metadata.model_name = modelName.trim();
      if (item.provider === "openai_compatible" && baseUrl.trim()) {
        metadata.base_url = baseUrl.trim();
      }
      metadata.is_default_ai = setAsDefault;
    }
    await saveKey.mutateAsync({
      provider: item.provider,
      api_key: apiKeyInput.trim() || undefined,
      metadata,
    });
    setApiKeyInput("");
  };

  const handleTest = async () => {
    await testKey.mutateAsync({
      provider: item.provider,
      api_key: apiKeyInput.trim() || undefined,
      model_name: isAiProvider && modelName.trim() ? modelName.trim() : undefined,
      base_url: item.provider === "openai_compatible" && baseUrl.trim() ? baseUrl.trim() : undefined,
    });
  };

  return (
    <Card className={isActiveDefault ? "border-primary/50" : undefined}>
      <CardHeader className="pb-3">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border bg-background">
              <ProviderLogo provider={item.provider} className="h-4 w-4" />
            </span>
            <div className="min-w-0">
              <CardTitle className="text-base">{item.label}</CardTitle>
              <CardDescription className="truncate">{item.description}</CardDescription>
            </div>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            {item.configured ? (
              <Badge variant="secondary" className="font-mono text-xs">
                {item.key_hint}
              </Badge>
            ) : item.using_platform_default ? (
              <Badge variant="secondary" className="text-xs">
                Platform Key
              </Badge>
            ) : null}

            {isAiProvider && (
              <Switch
                id={`active-switch-${item.provider}`}
                aria-label={`Set ${item.label} as active AI provider`}
                checked={setAsDefault}
                onCheckedChange={setSetAsDefault}
              />
            )}
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor={`key-${item.provider}`}>
              {item.configured ? "Replace API Key" : "API Key"}
            </Label>
            <Input
              id={`key-${item.provider}`}
              type="password"
              autoComplete="new-password"
              placeholder={item.configured ? `Current: ${item.key_hint}` : "Paste secret API key..."}
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
            />
          </div>
          {isAiProvider && (
            <div className="space-y-2">
              <Label htmlFor={`model-${item.provider}`}>Model Name (Optional)</Label>
              <Input
                id={`model-${item.provider}`}
                placeholder={MODEL_PLACEHOLDERS[item.provider] ?? "Model identifier"}
                value={modelName}
                onChange={(e) => setModelName(e.target.value)}
              />
            </div>
          )}
          {item.provider === "openai_compatible" && (
            <div className="space-y-2 sm:col-span-2">
              <Label htmlFor="compat-base-url">Base URL</Label>
              <Input
                id="compat-base-url"
                placeholder="https://api.groq.com/openai/v1"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            onClick={handleSave}
            disabled={isBusy || !canSave}
            size="sm"
          >
            {saveKey.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {apiKeyInput.trim() ? "Save Key" : "Save Changes"}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={handleTest}
            disabled={isBusy || (!apiKeyInput.trim() && !item.configured)}
            size="sm"
          >
            {testKey.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            Test Connection
          </Button>
          {item.configured && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-destructive hover:text-destructive ml-auto"
              onClick={() => deleteKey.mutate(item.provider)}
              disabled={isBusy}
            >
              <Trash2 className="mr-1.5 h-4 w-4" />
              Remove
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function ApiKeysCard() {
  const { data: items, isLoading } = useOrgApiKeys();

  if (isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-44 w-full" />
        <Skeleton className="h-44 w-full" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {(items ?? []).map((item) => (
        <ProviderKeyRow key={item.provider} item={item} />
      ))}
    </div>
  );
}
