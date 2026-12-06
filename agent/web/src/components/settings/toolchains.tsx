import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api, json } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

type Environment = {
  commands: { name: string; path: string }[];
  packages: { name: string; version: string }[];
  command_count: number;
  package_count: number;
  worker_configured: boolean;
  jobs: { id: string; apt: string[]; state: string; detail: string }[];
};
const states: Record<string, string> = {
  queued: "排队",
  building: "构建中",
  waiting_idle: "等待空闲",
  applying: "切换中",
  ready: "已就绪",
  failed: "失败",
};

export function ToolchainSettings() {
  const [query, setQuery] = useState("");
  const [packages, setPackages] = useState("");
  const cache = useQueryClient();
  const environment = useQuery({
    queryKey: ["toolchains", query],
    queryFn: () =>
      api<Environment>(`/toolchains?q=${encodeURIComponent(query)}`),
    refetchInterval: 5000,
  });
  const install = useMutation({
    mutationFn: () =>
      api(
        "/toolchains",
        json("POST", { apt: packages.split(/[\s,]+/).filter(Boolean) }),
      ),
    onSuccess: () => {
      setPackages("");
      cache.invalidateQueries({ queryKey: ["toolchains"] });
      toast.success("依赖请求已保存");
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const data = environment.data;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-3">
        <Input
          className="max-w-md"
          aria-label="安装依赖"
          placeholder="mariadb-client, redis-tools"
          value={packages}
          onChange={(e) => setPackages(e.target.value)}
        />
        <Button
          disabled={
            !packages.trim() || install.isPending || !data?.worker_configured
          }
          onClick={() => install.mutate()}
        >
          安装依赖
        </Button>
        {data && !data.worker_configured && (
          <Badge variant="secondary">在线安装未启用</Badge>
        )}
      </div>
      {environment.error && (
        <p className="text-sm text-destructive">{environment.error.message}</p>
      )}
      {!!data?.jobs.length && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>依赖</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>进度</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.jobs.map((job) => (
              <TableRow key={job.id}>
                <TableCell>{job.apt.join(", ")}</TableCell>
                <TableCell>
                  <Badge variant="secondary">
                    {states[job.state] || job.state}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-lg whitespace-pre-wrap break-words">
                  {job.detail}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <Input
        className="max-w-md"
        aria-label="查找工具链"
        placeholder="查找命令或软件包"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="grid gap-8 lg:grid-cols-2">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>命令 · {data?.command_count || 0}</TableHead>
              <TableHead>路径</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data?.commands.map((item) => (
              <TableRow key={item.name}>
                <TableCell>{item.name}</TableCell>
                <TableCell>{item.path}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>软件包 · {data?.package_count || 0}</TableHead>
              <TableHead>版本</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data?.packages.map((item) => (
              <TableRow key={item.name}>
                <TableCell>{item.name}</TableCell>
                <TableCell>{item.version}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
