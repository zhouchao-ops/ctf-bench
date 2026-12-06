import { Check, RefreshCw } from "lucide-react";
import { useMutation } from "@tanstack/react-query";
import { api, pretty, type Status } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Code, Pending } from "@/components/shared";

export function ConnectionSettings({ status }: { status?: Status }) {
  const check = useMutation({ mutationFn: () => api("/status") });
  const endpoint = status?.endpoint || "http://localhost:8765/mcp";
  const config = {
    mcpServers: {
      "kali-toolbox": {
        type: "http",
        url: endpoint,
        headers: { Authorization: "Bearer ${KALI_MCP_TOKEN}" },
      },
    },
  };
  return (
    <>
      <div className="mb-5 flex justify-end">
        <Button
          variant="secondary"
          disabled={check.isPending}
          onClick={() => check.mutate()}
        >
          {check.isPending ? (
            <Pending />
          ) : check.isSuccess ? (
            <Check />
          ) : (
            <RefreshCw />
          )}
          {check.isSuccess ? "服务在线" : "检查服务"}
        </Button>
      </div>
      <div className="max-w-4xl space-y-6">
        <div className="rounded-xl bg-white p-6 shadow-xs">
          <dl className="grid gap-6 sm:grid-cols-2">
            <div>
              <dt className="mb-2 text-xs text-muted-foreground">MCP 地址</dt>
              <dd className="break-all font-mono text-sm">{endpoint}</dd>
            </div>
            <div>
              <dt className="mb-2 text-xs text-muted-foreground">传输协议</dt>
              <dd className="text-sm">Streamable HTTP</dd>
            </div>
            <div>
              <dt className="mb-2 text-xs text-muted-foreground">运行环境</dt>
              <dd className="text-sm">Kali Linux · Docker</dd>
            </div>
            <div>
              <dt className="mb-2 text-xs text-muted-foreground">认证</dt>
              <dd className="text-sm">Bearer Token</dd>
            </div>
          </dl>
        </div>
        <div className="rounded-xl bg-white p-6 shadow-xs">
          <h2 className="mb-5 font-medium">启明客户端连接</h2>
          <Tabs defaultValue="json">
            <TabsList className="mb-4">
              <TabsTrigger value="json">.mcp.json</TabsTrigger>
              <TabsTrigger value="cli">CLI</TabsTrigger>
            </TabsList>
            <TabsContent value="json">
              <Code value={pretty(config)} />
            </TabsContent>
            <TabsContent value="cli">
              <Code
                value={`python3 scripts/qiming.py --url ${endpoint.replace(/\/mcp$/, "")}`}
              />
            </TabsContent>
          </Tabs>
        </div>
        {check.error && (
          <p role="alert" className="text-sm text-red-700">
            {check.error.message}
          </p>
        )}
      </div>
    </>
  );
}
