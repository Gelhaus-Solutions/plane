# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Third party imports
from celery import shared_task

# Django imports
from django.template.loader import render_to_string

# Module imports
from plane.authentication.utils.email_change import is_current_address_code_live
from plane.utils.exception_logger import log_exception
from plane.utils.mail import MAIL_TASK, TransientMailError, send_mail


@shared_task(**MAIL_TASK)
def send_email_update_magic_code(self, email, token, new_email=None):
    """
    Send a code that confirms an email change.

    Args:
        email: The address the code is sent to
        token: The code
        new_email: The address the account would move to; only given when the code goes to the current address
    """
    try:
        # This mail names the new address, so it is dropped if the request was superseded while queued
        if new_email and not is_current_address_code_live(email, new_email, token):
            return

        # Send the mail
        subject = "Confirm your email address change" if new_email else "Verify your new email address"
        template = "emails/user/email_change_code.html" if new_email else "emails/auth/magic_signin.html"
        context = {"code": token, "email": email, "new_email": new_email}

        html_content = render_to_string(template, context)
        send_mail("email_change_code", email, subject, html_content, task=self)
        return
    except TransientMailError:
        raise
    except Exception as e:
        log_exception(e)
        return


@shared_task(**MAIL_TASK)
def send_email_update_confirmation(self, email):
    """
    Send a confirmation email to the user after their email address has been successfully updated.

    Args:
        email: The new email address that was successfully updated
    """
    try:
        # Send the confirmation email
        subject = "Plane email address successfully updated"
        context = {"email": email}

        html_content = render_to_string("emails/user/email_updated.html", context)
        send_mail("email_changed", email, subject, html_content, task=self)
        return
    except TransientMailError:
        raise
    except Exception as e:
        log_exception(e)
        return
