"use client";

import { useMemo, useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  Loader2,
  Pencil,
  Plus,
  Shield,
  ShieldCheck,
  Trash2,
  UserPlus,
} from "lucide-react";
import { toast } from "sonner";
import { ORGANIZATION_ROLE_OPTIONS } from "@/constants";
import { useAuth } from "@/context/auth-context";
import {
  useAddOrganizationMember,
  useOrganizationMembers,
  useRemoveOrganizationMember,
  useUpdateOrganizationMember,
} from "@/hooks/use-organizations";
import {
  useCreatePermission,
  useCreateRole,
  useDeleteRole,
  usePermissions,
  useRoles,
  useUpdateRole,
} from "@/hooks/use-rbac";
import type { OrganizationRole, Permission, Role } from "@/types/api";
import { formatDateTime } from "@/utils/formatters";
import { evaluatePasswordStrength } from "@/utils/password";
import { PasswordChecklist } from "@/components/auth/password-checklist";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export default function TeamManagementPage() {
  const { user, activeOrgId, activeOrganization } = useAuth();
  const { data: members, isLoading: loadingMembers } =
    useOrganizationMembers(activeOrgId);
  const { data: roles, isLoading: loadingRoles } = useRoles();
  const { data: permissions } = usePermissions();

  const addMember = useAddOrganizationMember(activeOrgId);
  const updateMember = useUpdateOrganizationMember(activeOrgId);
  const removeMember = useRemoveOrganizationMember(activeOrgId);

  const createRole = useCreateRole();
  const updateRole = useUpdateRole();
  const deleteRole = useDeleteRole();
  const createPermission = useCreatePermission();

  // Add Member Modal State
  const [openAddMember, setOpenAddMember] = useState(false);
  const [memberName, setMemberName] = useState("");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberPassword, setMemberPassword] = useState("");
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [createdTempInfo, setCreatedTempInfo] = useState<{
    email: string;
    password: string;
  } | null>(null);
  const [copiedPwd, setCopiedPwd] = useState(false);

  // Role Modal State
  const [openRoleDialog, setOpenRoleDialog] = useState(false);
  const [editingRole, setEditingRole] = useState<Role | null>(null);
  const [roleName, setRoleName] = useState("");
  const [roleDesc, setRoleDesc] = useState("");
  const [selectedPermIds, setSelectedPermIds] = useState<string[]>([]);

  // SuperAdmin Create Permission Modal State
  const [openPermDialog, setOpenPermDialog] = useState(false);
  const [permCode, setPermCode] = useState("");
  const [permName, setPermName] = useState("");
  const [permCategory, setPermCategory] = useState("GENERAL");
  const [permDesc, setPermDesc] = useState("");

  const currentMember = members?.find((m) => m.user_id === user?.id);
  const isSuperAdmin = user?.role === "ADMIN";
  const canManageTeam =
    isSuperAdmin ||
    currentMember?.role === "OWNER" ||
    currentMember?.role === "ADMIN" ||
    currentMember?.role === "MANAGER";
  const canManageRoles =
    isSuperAdmin ||
    currentMember?.role === "OWNER" ||
    currentMember?.role === "ADMIN";

  const permissionsByCategory = useMemo(() => {
    const groups: Record<string, Permission[]> = {};
    (permissions ?? []).forEach((p) => {
      if (!groups[p.category]) groups[p.category] = [];
      groups[p.category].push(p);
    });
    return groups;
  }, [permissions]);

  const handleAddMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (memberPassword.trim()) {
      const { isValid } = evaluatePasswordStrength(memberPassword);
      if (!isValid) {
        toast.error(
          "Initial password does not meet complexity requirements, or leave blank to auto-generate."
        );
        return;
      }
    }

    const matchedRole = roles?.find((r) => r.id === selectedRoleId);
    const baseRole: OrganizationRole =
      matchedRole &&
      ["OWNER", "ADMIN", "MANAGER", "AGENT"].includes(
        matchedRole.slug.toUpperCase()
      )
        ? (matchedRole.slug.toUpperCase() as OrganizationRole)
        : "AGENT";

    const res = await addMember.mutateAsync({
      name: memberName.trim(),
      email: memberEmail.trim(),
      password: memberPassword.trim() || undefined,
      role: baseRole,
      custom_role_id: selectedRoleId || undefined,
    });

    if (res.temporary_password) {
      setCreatedTempInfo({
        email: res.email,
        password: res.temporary_password,
      });
    }
    setMemberName("");
    setMemberEmail("");
    setMemberPassword("");
    setSelectedRoleId("");
    setOpenAddMember(false);
  };

  const openCreateRole = () => {
    setEditingRole(null);
    setRoleName("");
    setRoleDesc("");
    setSelectedPermIds([]);
    setOpenRoleDialog(true);
  };

  const openEditRole = (role: Role) => {
    setEditingRole(role);
    setRoleName(role.name);
    setRoleDesc(role.description ?? "");
    setSelectedPermIds(role.permissions.map((p) => p.id));
    setOpenRoleDialog(true);
  };

  const togglePerm = (permId: string) => {
    setSelectedPermIds((prev) =>
      prev.includes(permId)
        ? prev.filter((id) => id !== permId)
        : [...prev, permId]
    );
  };

  const handleSaveRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (editingRole) {
      await updateRole.mutateAsync({
        roleId: editingRole.id,
        payload: {
          name: editingRole.is_system ? undefined : roleName.trim(),
          description: roleDesc.trim(),
          permission_ids: selectedPermIds,
        },
      });
    } else {
      await createRole.mutateAsync({
        name: roleName.trim(),
        description: roleDesc.trim() || undefined,
        permission_ids: selectedPermIds,
      });
    }
    setOpenRoleDialog(false);
  };

  const handleCreatePermission = async (e: React.FormEvent) => {
    e.preventDefault();
    await createPermission.mutateAsync({
      code: permCode.trim().toLowerCase(),
      name: permName.trim(),
      category: permCategory.trim().toUpperCase(),
      description: permDesc.trim() || undefined,
    });
    setPermCode("");
    setPermName("");
    setPermDesc("");
    setOpenPermDialog(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight">
              Team, Roles &amp; RBAC
            </h1>
            {isSuperAdmin && <Badge>SuperAdmin</Badge>}
          </div>
          <p className="text-sm text-muted-foreground">
            Create permissions, attach them to roles, and assign roles to users
            in{" "}
            <span className="font-medium text-foreground">
              {activeOrganization?.name ?? "your workspace"}
            </span>
            .
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {canManageRoles && (
            <Button variant="outline" onClick={openCreateRole}>
              <ShieldCheck className="mr-2 h-4 w-4" />
              Create Role
            </Button>
          )}
          {canManageTeam && (
            <Button
              onClick={() => {
                const defaultAgent = roles?.find((r) => r.slug === "agent");
                if (defaultAgent && !selectedRoleId) {
                  setSelectedRoleId(defaultAgent.id);
                }
                setOpenAddMember(true);
              }}
            >
              <UserPlus className="mr-2 h-4 w-4" />
              Add Team Member
            </Button>
          )}
        </div>
      </div>

      {/* Initial Password Created Banner */}
      {createdTempInfo && (
        <Card className="border-emerald-500/40 bg-emerald-500/5">
          <CardContent className="pt-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="space-y-1">
              <p className="text-sm font-semibold flex items-center gap-2">
                <KeyRound className="h-4 w-4 text-emerald-500" />
                User Created with Initial Password
              </p>
              <p className="text-xs text-muted-foreground">
                Share these credentials with{" "}
                <span className="font-mono text-foreground">
                  {createdTempInfo.email}
                </span>
                . They will be prompted to change their password on first login.
              </p>
              <p className="text-xs font-mono bg-background/80 border rounded px-2.5 py-1 inline-block">
                Initial Password: {createdTempInfo.password}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  void navigator.clipboard.writeText(createdTempInfo.password);
                  setCopiedPwd(true);
                  setTimeout(() => setCopiedPwd(false), 2000);
                }}
              >
                {copiedPwd ? (
                  <Check className="mr-1.5 h-3.5 w-3.5 text-emerald-500" />
                ) : (
                  <Copy className="mr-1.5 h-3.5 w-3.5" />
                )}
                {copiedPwd ? "Copied" : "Copy Password"}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setCreatedTempInfo(null)}
              >
                Dismiss
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      <Tabs defaultValue="members" className="space-y-4">
        <TabsList>
          <TabsTrigger value="members">Team Members</TabsTrigger>
          <TabsTrigger value="roles">Roles &amp; Permissions</TabsTrigger>
        </TabsList>

        {/* TAB 1: Team Members */}
        <TabsContent value="members">
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <Shield className="h-4 w-4" />
                Organization Members ({members?.length ?? 0})
              </CardTitle>
              <CardDescription>
                Assign any system or custom RBAC role to members of{" "}
                {activeOrganization?.name ?? "this organization"}.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {loadingMembers ? (
                <div className="space-y-2">
                  <Skeleton className="h-12 w-full" />
                  <Skeleton className="h-12 w-full" />
                </div>
              ) : (members ?? []).length === 0 ? (
                <p className="text-sm text-muted-foreground py-8 text-center">
                  No organization members found.
                </p>
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Name</TableHead>
                      <TableHead>Email</TableHead>
                      <TableHead>Assigned Role</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead>Joined</TableHead>
                      {canManageRoles && (
                        <TableHead className="text-right">Actions</TableHead>
                      )}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(members ?? []).map((member) => {
                      const isSelf = member.user_id === user?.id;
                      return (
                        <TableRow key={member.id}>
                          <TableCell className="font-medium">
                            <div className="flex items-center gap-2">
                              <span>{member.name}</span>
                              {isSelf && (
                                <Badge variant="outline" className="text-[10px]">
                                  You
                                </Badge>
                              )}
                              {member.must_change_password && (
                                <Badge
                                  variant="secondary"
                                  className="text-[10px]"
                                >
                                  Temp Password
                                </Badge>
                              )}
                            </div>
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {member.email}
                          </TableCell>
                          <TableCell>
                            {canManageRoles && roles && roles.length > 0 ? (
                              <Select
                                value={member.custom_role_id ?? undefined}
                                onValueChange={(val) =>
                                  val &&
                                  void updateMember.mutateAsync({
                                    userId: member.user_id,
                                    payload: { custom_role_id: val },
                                  })
                                }
                              >
                                <SelectTrigger className="h-8 w-40 text-xs">
                                  <SelectValue
                                    placeholder={
                                      member.custom_role_name ?? member.role
                                    }
                                  />
                                </SelectTrigger>
                                <SelectContent>
                                  {roles.map((r) => (
                                    <SelectItem
                                      key={r.id}
                                      value={r.id}
                                      className="text-xs"
                                    >
                                      {r.name}
                                    </SelectItem>
                                  ))}
                                </SelectContent>
                              </Select>
                            ) : (
                              <Badge variant="secondary">
                                {member.custom_role_name ?? member.role}
                              </Badge>
                            )}
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-2">
                              <Switch
                                checked={member.is_active}
                                disabled={!canManageRoles || isSelf}
                                onCheckedChange={(checked) =>
                                  void updateMember.mutateAsync({
                                    userId: member.user_id,
                                    payload: { is_active: checked },
                                  })
                                }
                              />
                              <span className="text-xs text-muted-foreground">
                                {member.is_active ? "Active" : "Disabled"}
                              </span>
                            </div>
                          </TableCell>
                          <TableCell className="text-xs text-muted-foreground">
                            {formatDateTime(member.created_at)}
                          </TableCell>
                          {canManageRoles && (
                            <TableCell className="text-right">
                              <Button
                                size="icon"
                                variant="ghost"
                                disabled={isSelf || removeMember.isPending}
                                title="Remove from organization"
                                onClick={() =>
                                  void removeMember.mutateAsync(member.user_id)
                                }
                              >
                                <Trash2 className="h-4 w-4 text-destructive" />
                              </Button>
                            </TableCell>
                          )}
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {/* TAB 2: Roles & Permissions */}
        <TabsContent value="roles" className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="text-sm text-muted-foreground">
              Configure granular permissions for each role in your organization.
            </p>
            {canManageRoles && (
              <Button
                size="sm"
                variant="outline"
                onClick={() => setOpenPermDialog(true)}
              >
                <Plus className="mr-1.5 h-3.5 w-3.5" />
                New Permission
              </Button>
            )}
          </div>

          {loadingRoles ? (
            <Skeleton className="h-40 w-full" />
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {(roles ?? []).map((r) => (
                <Card key={r.id}>
                  <CardHeader className="pb-3 flex flex-row items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <CardTitle className="text-base">{r.name}</CardTitle>
                        {r.is_system ? (
                          <Badge variant="outline" className="text-[10px]">
                            System
                          </Badge>
                        ) : (
                          <Badge variant="secondary" className="text-[10px]">
                            Custom
                          </Badge>
                        )}
                      </div>
                      <CardDescription className="text-xs mt-1">
                        {r.description || "Custom organization role"}
                      </CardDescription>
                    </div>
                    {canManageRoles && (
                      <div className="flex gap-1">
                        <Button
                          size="icon"
                          variant="ghost"
                          title="Edit permissions"
                          onClick={() => openEditRole(r)}
                        >
                          <Pencil className="h-4 w-4" />
                        </Button>
                        {!r.is_system && (
                          <Button
                            size="icon"
                            variant="ghost"
                            title="Delete role"
                            onClick={() => void deleteRole.mutateAsync(r.id)}
                          >
                            <Trash2 className="h-4 w-4 text-destructive" />
                          </Button>
                        )}
                      </div>
                    )}
                  </CardHeader>
                  <CardContent>
                    <div className="flex flex-wrap gap-1.5">
                      {r.permissions.length === 0 ? (
                        <span className="text-xs text-muted-foreground">
                          No permissions assigned
                        </span>
                      ) : (
                        r.permissions.map((p) => (
                          <Badge
                            key={p.id}
                            variant="secondary"
                            className="text-[11px] font-mono"
                          >
                            {p.code}
                          </Badge>
                        ))
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </TabsContent>
      </Tabs>

      {/* Add Member Dialog */}
      <Dialog open={openAddMember} onOpenChange={setOpenAddMember}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Add Team Member</DialogTitle>
            <DialogDescription>
              Create a user with an initial password and assign an RBAC role.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleAddMember} className="space-y-4">
            <div className="space-y-1.5">
              <Label>Full Name *</Label>
              <Input
                value={memberName}
                onChange={(e) => setMemberName(e.target.value)}
                placeholder="Priya Sharma"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label>Work Email *</Label>
              <Input
                type="email"
                value={memberEmail}
                onChange={(e) => setMemberEmail(e.target.value)}
                placeholder="priya@company.com"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label>Assign RBAC Role *</Label>
              <Select
                value={selectedRoleId}
                onValueChange={(val) => val && setSelectedRoleId(val)}
              >
                <SelectTrigger>
                  <SelectValue placeholder="Select a role" />
                </SelectTrigger>
                <SelectContent>
                  {(roles ?? []).map((r) => (
                    <SelectItem key={r.id} value={r.id}>
                      {r.name}
                    </SelectItem>
                  ))}
                  {(!roles || roles.length === 0) &&
                    ORGANIZATION_ROLE_OPTIONS.map((r) => (
                      <SelectItem key={r} value={r}>
                        {r}
                      </SelectItem>
                    ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>Initial Password (leave blank to auto-generate)</Label>
              <Input
                type="password"
                value={memberPassword}
                onChange={(e) => setMemberPassword(e.target.value)}
                placeholder="Auto-generates LeadFlow@XXXX if left blank"
              />
              {memberPassword.length > 0 && (
                <PasswordChecklist password={memberPassword} />
              )}
            </div>
            <DialogFooter className="pt-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpenAddMember(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={addMember.isPending}>
                {addMember.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                <Plus className="mr-1.5 h-4 w-4" />
                Create &amp; Assign Role
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Create / Edit Role Permissions Dialog */}
      <Dialog open={openRoleDialog} onOpenChange={setOpenRoleDialog}>
        <DialogContent className="sm:max-w-3xl w-[95vw] max-h-[90vh] flex flex-col p-0 overflow-hidden">
          <DialogHeader className="px-6 pt-6 pb-4 border-b shrink-0">
            <DialogTitle>
              {editingRole ? `Edit Role: ${editingRole.name}` : "Create Custom Role"}
            </DialogTitle>
            <DialogDescription>
              Select which permissions belong to this role.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleSaveRole} className="flex flex-col flex-1 min-h-0">
            <div className="flex-1 min-h-0 overflow-y-auto px-6 py-4 space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label>Role Name *</Label>
                  <Input
                    value={roleName}
                    onChange={(e) => setRoleName(e.target.value)}
                    disabled={Boolean(editingRole?.is_system)}
                    placeholder="e.g. Sales Executive"
                    required
                  />
                </div>
                <div className="space-y-1.5">
                  <Label>Description</Label>
                  <Input
                    value={roleDesc}
                    onChange={(e) => setRoleDesc(e.target.value)}
                    placeholder="What can this role do?"
                  />
                </div>
              </div>
              <div className="space-y-3">
                <Label>Permissions</Label>
                <div className="grid gap-3 md:grid-cols-2">
                  {Object.entries(permissionsByCategory).map(([cat, perms]) => (
                    <div key={cat} className="rounded-lg border p-3 space-y-2">
                      <p className="text-xs font-semibold text-muted-foreground">
                        {cat}
                      </p>
                      <div className="space-y-2">
                        {perms.map((p) => {
                          const checked = selectedPermIds.includes(p.id);
                          return (
                            <label
                              key={p.id}
                              className="flex items-start gap-2 text-xs cursor-pointer"
                            >
                              <input
                                type="checkbox"
                                className="mt-0.5 rounded border-input"
                                checked={checked}
                                onChange={() => togglePerm(p.id)}
                              />
                              <div>
                                <p className="font-medium">{p.name}</p>
                                <p className="text-[11px] font-mono text-muted-foreground">
                                  {p.code}
                                </p>
                              </div>
                            </label>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <DialogFooter className="m-0 px-6 py-4 border-t bg-background shrink-0">
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpenRoleDialog(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={createRole.isPending || updateRole.isPending}
              >
                {(createRole.isPending || updateRole.isPending) && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Save Role
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Create Organization Permission Dialog */}
      <Dialog open={openPermDialog} onOpenChange={setOpenPermDialog}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Create Organization Permission</DialogTitle>
            <DialogDescription>
              Add a custom permission code for {activeOrganization?.name} (format: resource:action).
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreatePermission} className="space-y-4">
            <div className="space-y-1.5">
              <Label>Permission Code *</Label>
              <Input
                value={permCode}
                onChange={(e) => setPermCode(e.target.value)}
                placeholder="e.g. billing:manage"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label>Display Name *</Label>
              <Input
                value={permName}
                onChange={(e) => setPermName(e.target.value)}
                placeholder="Manage Billing"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label>Category</Label>
              <Input
                value={permCategory}
                onChange={(e) => setPermCategory(e.target.value)}
                placeholder="BILLING"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label>Description</Label>
              <Input
                value={permDesc}
                onChange={(e) => setPermDesc(e.target.value)}
                placeholder="Optional description"
              />
            </div>
            <DialogFooter className="pt-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setOpenPermDialog(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={createPermission.isPending}>
                {createPermission.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                Create Permission
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
