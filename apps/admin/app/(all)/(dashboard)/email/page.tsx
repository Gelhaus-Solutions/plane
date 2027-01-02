/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useEffect, useState } from "react";
import { observer } from "mobx-react";
import useSWR from "swr";
import { Switch } from "@makeplane/propel/components/switch";
// components
import { PageWrapper } from "@/components/common/page-wrapper";
import { Skeleton } from "@plane/blocks/skeleton";
import { setToast } from "@plane/blocks/toast";
// hooks
import { useInstance } from "@/hooks/store";
// types
import type { Route } from "./+types/page";
// local
import { DeliveryLog } from "./delivery-log";
import { InstanceEmailForm } from "./email-config-form";
import { useDeliveryLog } from "./use-delivery-log";
import type { TStatusFilter } from "./use-delivery-log";

const InstanceEmailPage = observer(function InstanceEmailPage(_props: Route.ComponentProps) {
  // store
  const { fetchInstanceConfigurations, formattedConfig, disableEmail } = useInstance();

  const { isLoading } = useSWR("INSTANCE_CONFIGURATIONS", () => fetchInstanceConfigurations());

  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isSMTPEnabled, setIsSMTPEnabled] = useState(false);
  const [status, setStatus] = useState<TStatusFilter>("all");
  const [kind, setKind] = useState("");
  const delivery = useDeliveryLog(status, kind);

  const handleToggle = async () => {
    if (isSMTPEnabled) {
      setIsSubmitting(true);
      try {
        await disableEmail();
        setIsSMTPEnabled(false);
        await delivery.reload();
        setToast({
          title: "Email feature disabled",
          message: "Email feature has been disabled",
          type: "success",
        });
      } catch (_error) {
        setToast({
          title: "Error disabling email",
          message: "Failed to disable email feature. Please try again.",
          type: "error",
        });
      } finally {
        setIsSubmitting(false);
      }
      return;
    }
    setIsSMTPEnabled(true);
  };
  useEffect(() => {
    if (formattedConfig) {
      setIsSMTPEnabled(formattedConfig.ENABLE_SMTP === "1");
    }
  }, [formattedConfig]);

  return (
    <PageWrapper
      header={{
        title: "Mail",
        description: "How Plane sends mail, and whether it arrived.",
        actions: isLoading ? (
          <Skeleton>
            <Skeleton.Item width="24px" height="16px" className="rounded-full" />
          </Skeleton>
        ) : (
          <Switch
            aria-label="Enable SMTP email"
            checked={isSMTPEnabled}
            onCheckedChange={handleToggle}
            size="sm"
            disabled={isSubmitting}
          />
        ),
      }}
    >
      <div className="flex flex-col gap-6">
        {isSMTPEnabled &&
          !isLoading &&
          (formattedConfig ? (
            <InstanceEmailForm config={formattedConfig} log={delivery.log} onChanged={delivery.reload} />
          ) : (
            <Skeleton>
              <Skeleton.Item height="260px" width="100%" />
            </Skeleton>
          ))}
        <DeliveryLog
          delivery={delivery}
          status={status}
          kind={kind}
          onStatusChange={setStatus}
          onKindChange={setKind}
        />
      </div>
    </PageWrapper>
  );
});

export const meta: Route.MetaFunction = () => [{ title: "Mail - God Mode" }];

export default InstanceEmailPage;
