/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import { useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { Button } from "@makeplane/propel/components/button";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { Input, InputGroup } from "@makeplane/propel/components/input";
import { Select, SelectContent, SelectItem, SelectList, SelectTrigger } from "@makeplane/propel/components/select";
import { HideOutline, ShowOutline } from "@makeplane/propel/icons";
import type { IEmailDeliveryLog, IFormattedInstanceConfiguration, TInstanceEmailConfigurationKeys } from "@plane/types";
import { cn } from "@plane/utils";
// components
import { setToast } from "@plane/blocks/toast";
// hooks
import { useInstance } from "@/hooks/store";
// local components
import { duration, mailTime } from "./mail-format";
import { SettingsCard, SettingsGroup, SettingsRow } from "./settings-group";
import { SendTestEmailModal } from "./test-email-modal";

type IInstanceEmailForm = {
  config: IFormattedInstanceConfiguration;
  log: IEmailDeliveryLog | undefined;
  /** The settings or the log may have moved: fetch the log again */
  onChanged: () => void;
};

type EmailFormValues = Record<TInstanceEmailConfigurationKeys, string>;

type TEmailSecurityKeys = "EMAIL_USE_TLS" | "EMAIL_USE_SSL" | "NONE";

const EMAIL_SECURITY_OPTIONS: { [key in TEmailSecurityKeys]: string } = {
  EMAIL_USE_TLS: "TLS",
  EMAIL_USE_SSL: "SSL",
  NONE: "No email security",
};

type TTextFieldProps = {
  control: ReturnType<typeof useForm<EmailFormValues>>["control"];
  name: TInstanceEmailConfigurationKeys;
  label: string;
  placeholder: string;
  width: string;
  required?: boolean;
  secret?: boolean;
  autoComplete?: string;
};

/** An input that sits in its row: the row's title is what it is about, `label` names it. */
function TextField(props: TTextFieldProps) {
  const { control, name, label, placeholder, width, required = false, secret = false, autoComplete = "off" } = props;
  const [isShown, setIsShown] = useState(false);

  return (
    <Controller
      control={control}
      name={name}
      rules={{ required }}
      render={({ field: { value, onChange, ref }, fieldState }) => (
        <div className={width}>
          <InputGroup size="lg">
            <Input
              size="lg"
              ref={ref}
              name={name}
              aria-label={label}
              aria-invalid={fieldState.invalid || undefined}
              required={required}
              type={secret && !isShown ? "password" : "text"}
              value={value ?? ""}
              onChange={onChange}
              placeholder={placeholder}
              autoComplete={autoComplete}
            />
            {secret && (
              <IconButton
                type="button"
                variant="ghost"
                size="sm"
                aria-label={`Show ${label}`}
                aria-pressed={isShown}
                icon={<Icon icon={isShown ? HideOutline : ShowOutline} />}
                onClick={() => setIsShown((shown) => !shown)}
              />
            )}
          </InputGroup>
        </div>
      )}
    />
  );
}

function sendingState(log: IEmailDeliveryLog) {
  if (!log.configured || !log.sender) return { label: "Not set up", tone: "text-warning-primary" };
  if (log.last_test?.status === "failed") return { label: "Failing", tone: "text-danger-primary" };
  return { label: "Sending", tone: "text-success-primary" };
}

function lastTestLine(log: IEmailDeliveryLog | undefined) {
  const test = log?.last_test;
  if (!test) return undefined;
  if (test.status === "failed") return `Last test mail failed at ${mailTime(test.created_at)}: ${test.reason}`;
  return `Last test mail went out at ${mailTime(test.created_at)}.`;
}

export function InstanceEmailForm(props: IInstanceEmailForm) {
  const { config, log, onChanged } = props;
  // states
  const [isSendTestEmailModalOpen, setIsSendTestEmailModalOpen] = useState(false);
  // store hooks
  const { updateInstanceConfigurations } = useInstance();
  // form data
  const {
    handleSubmit,
    watch,
    setValue,
    control,
    reset,
    formState: { isValid, isDirty, isSubmitting },
  } = useForm<EmailFormValues>({
    mode: "onChange",
    defaultValues: {
      EMAIL_HOST: config["EMAIL_HOST"],
      EMAIL_PORT: config["EMAIL_PORT"],
      EMAIL_HOST_USER: config["EMAIL_HOST_USER"],
      EMAIL_HOST_PASSWORD: config["EMAIL_HOST_PASSWORD"],
      EMAIL_USE_TLS: config["EMAIL_USE_TLS"],
      EMAIL_USE_SSL: config["EMAIL_USE_SSL"],
      EMAIL_FROM: config["EMAIL_FROM"],
      ENABLE_SMTP: config["ENABLE_SMTP"],
    },
  });

  const onSubmit = async (formData: EmailFormValues) => {
    const payload: Partial<EmailFormValues> = { ...formData, ENABLE_SMTP: "1" };

    try {
      await updateInstanceConfigurations(payload);
      // the saved values become the new baseline, so Save disables again until the next edit
      reset(payload);
      onChanged();
      setToast({
        type: "success",
        title: "Success",
        message: "Email Settings updated successfully",
      });
    } catch (err) {
      console.error(err);
    }
  };

  const useTLSValue = watch("EMAIL_USE_TLS");
  const useSSLValue = watch("EMAIL_USE_SSL");
  const emailSecurityKey: TEmailSecurityKeys = useMemo(() => {
    if (useTLSValue === "1") return "EMAIL_USE_TLS";
    if (useSSLValue === "1") return "EMAIL_USE_SSL";
    return "NONE";
  }, [useTLSValue, useSSLValue]);

  const handleEmailSecurityChange = (key: TEmailSecurityKeys) => {
    setValue("EMAIL_USE_TLS", key === "EMAIL_USE_TLS" ? "1" : "0", { shouldDirty: true });
    setValue("EMAIL_USE_SSL", key === "EMAIL_USE_SSL" ? "1" : "0", { shouldDirty: true });
  };

  const state = log ? sendingState(log) : undefined;
  const retries = log ? `${log.max_tries} tries within ${duration(log.retry_window_seconds)}` : "";

  return (
    <>
      <SendTestEmailModal
        isOpen={isSendTestEmailModalOpen}
        handleClose={() => {
          setIsSendTestEmailModalOpen(false);
          onChanged();
        }}
      />
      <SettingsGroup
        title="Server"
        actions={
          <Button
            variant="primary"
            size="sm"
            stretch="auto"
            onClick={handleSubmit(onSubmit)}
            loading={isSubmitting}
            disabled={!isValid || !isDirty}
            label={isSubmitting ? "Saving" : "Save changes"}
          />
        }
      >
        <SettingsCard>
          <SettingsRow title="Status" description={lastTestLine(log)}>
            {state && (
              <span className={cn("flex items-center gap-1.5 text-13 font-medium", state.tone)}>
                <span className="size-2 rounded-full bg-current" aria-hidden="true" />
                {state.label}
              </span>
            )}
            <Button
              variant="secondary"
              size="sm"
              stretch="auto"
              onClick={() => setIsSendTestEmailModalOpen(true)}
              disabled={!isValid || isDirty}
              label="Send a test mail"
            />
          </SettingsRow>
          <SettingsRow title="SMTP server">
            <TextField
              control={control}
              name="EMAIL_HOST"
              label="SMTP host"
              placeholder="smtp.example.com"
              width="w-52"
              required
            />
            <TextField control={control} name="EMAIL_PORT" label="SMTP port" placeholder="587" width="w-20" required />
            <Select
              items={EMAIL_SECURITY_OPTIONS}
              value={emailSecurityKey}
              onValueChange={(value) => handleEmailSecurityChange(value as TEmailSecurityKeys)}
            >
              <SelectTrigger variant="secondary" size="lg" aria-label="Email security" />
              <SelectContent>
                <SelectList>
                  {Object.entries(EMAIL_SECURITY_OPTIONS).map(([key, value]) => (
                    <SelectItem key={key} value={key} label={value} size="lg" />
                  ))}
                </SelectList>
              </SelectContent>
            </Select>
          </SettingsRow>
          <SettingsRow title="Sign-in">
            <TextField
              control={control}
              name="EMAIL_HOST_USER"
              label="SMTP username"
              placeholder="Username"
              width="w-52"
            />
            <TextField
              control={control}
              name="EMAIL_HOST_PASSWORD"
              label="SMTP password"
              placeholder="Password"
              width="w-44"
              secret
              autoComplete="new-password"
            />
          </SettingsRow>
          <SettingsRow title="Sender" description="Required. Plane never falls back to a makeplane address.">
            <TextField
              control={control}
              name="EMAIL_FROM"
              label="Sender address"
              placeholder="Plane <plane@example.com>"
              width="w-64"
              required
            />
          </SettingsRow>
          <SettingsRow
            title="Retries"
            description="Connection problems and 4xx answers retry by themselves; a 5xx is final."
          >
            <span className="text-caption-md-regular text-tertiary">{retries}</span>
          </SettingsRow>
        </SettingsCard>
      </SettingsGroup>
    </>
  );
}
