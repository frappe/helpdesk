<template>
  <Dialog v-model:open="show" :title="__('Change Password')">
    <template #default>
      <div class="flex flex-col gap-4">
        <!-- Without its own username field and `new-password`, the browser fills
             the saved login: the password here, the username into whatever text
             field the page has (the portal's article search). -->
        <input
          type="text"
          autocomplete="username"
          :value="email"
          readonly
          hidden
        />
        <div>
          <Password
            v-model="newPassword"
            :placeholder="__('New Password')"
            autocomplete="new-password"
            maxLength="50"
          >
            <template #prefix>
              <LockKeyhole class="size-4 text-ink-gray-4" />
            </template>
          </Password>
        </div>
        <div>
          <Password
            v-model="confirmPassword"
            :placeholder="__('Confirm Password')"
            autocomplete="new-password"
            maxLength="50"
          >
            <template #prefix>
              <LockKeyhole class="size-4 text-ink-gray-4" />
            </template>
          </Password>
        </div>
      </div>
    </template>
    <template #actions>
      <div class="flex justify-between items-center">
        <div>
          <p
            v-if="confirmPasswordMessage"
            class="text-sm text-ink-gray-5"
            :class="
              confirmPasswordMessage === __('Passwords match')
                ? 'text-ink-green-6'
                : 'text-ink-red-6'
            "
          >
            {{ confirmPasswordMessage }}
          </p>
        </div>

        <Button
          variant="solid"
          :label="__('Update')"
          :disabled="
            !newPassword ||
            !confirmPassword ||
            newPassword !== confirmPassword ||
            !isStrongPassword(newPassword)
          "
          :loading="updatePassword.loading"
          @click="updatePassword.submit()"
        />
      </div>
    </template>
  </Dialog>
</template>
<script setup lang="ts">
import LockKeyhole from "~icons/lucide/lock-keyhole";
import { createResource, Dialog, Password, toast } from "frappe-ui";
import { ref, watch } from "vue";
import { __ } from "./translation";

const props = defineProps<{ user: string; email: string }>();

const show = defineModel<boolean>();

const newPassword = ref("");
const confirmPassword = ref("");
const confirmPasswordMessage = ref("");

const updatePassword = createResource({
  url: "frappe.client.set_value",
  makeParams() {
    return {
      doctype: "User",
      name: props.user,
      fieldname: "new_password",
      value: newPassword.value,
    };
  },
  onSuccess: () => {
    toast.success(__("Password updated successfully."));
    show.value = false;
    newPassword.value = "";
    confirmPassword.value = "";
    confirmPasswordMessage.value = "";
  },
});

function isStrongPassword(password) {
  const regex = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z\d\s]).{8,}$/;
  return regex.test(password);
}

watch([newPassword, confirmPassword], () => {
  confirmPasswordMessage.value = "";

  if (newPassword.value.length < 8) {
    confirmPasswordMessage.value = __("Password must be at least 8 characters");
    return;
  } else if (!isStrongPassword(newPassword.value)) {
    confirmPasswordMessage.value = __(
      "Password must contain lowercase, uppercase, number, and symbol"
    );
    return;
  }

  if (
    confirmPassword.value.length &&
    newPassword.value !== confirmPassword.value
  ) {
    confirmPasswordMessage.value = __("Passwords do not match");
  } else if (
    newPassword.value === confirmPassword.value &&
    newPassword.value.length &&
    confirmPassword.value.length
  ) {
    confirmPasswordMessage.value = __("Passwords match");
  }
});
</script>
