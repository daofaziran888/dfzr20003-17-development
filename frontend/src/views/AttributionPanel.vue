<template>
  <section class="attribution-panel" data-testid="attribution-panel">
    <div class="panel-head">
      <h3>认领批次流程</h3>
      <button class="btn primary" data-testid="open-batch-create" type="button" @click="showCreate = true">
        创建认领批次
      </button>
    </div>

    <div class="batch-bar">
      <label class="batch-picker">
        <span>当前批次</span>
        <select v-model="selectedNo" data-testid="batch-select" @change="loadBatch">
          <option value="" disabled>选择认领批次</option>
          <option v-for="batch in batches" :key="batch.批次号" :value="batch.批次号">
            {{ batch.批次号 }}（{{ batch.status }}，{{ batch.已确认件数 }}/{{ batch.拟署名作品数 }} 件）
          </option>
        </select>
      </label>
      <template v-if="batch">
        <button class="btn" type="button" :disabled="batch.status !== '草稿'" data-testid="confirm-batch" @click="doConfirm">
          确认批次并送达确认单
        </button>
        <button class="btn" type="button" :disabled="!batch.发送次数" data-testid="resend-batch" @click="doResend">
          重发原批次
        </button>
        <button class="btn" type="button" data-testid="group-cert" @click="doGroupCertificate">
          出具成组作者证明
        </button>
        <button class="btn accent" type="button" data-testid="reconcile" @click="doReconcile">
          逐件对账
        </button>
      </template>
    </div>

    <p v-if="message" class="flow-message" data-testid="flow-message">{{ message }}</p>

    <table v-if="batch" class="data-table" data-testid="batch-items">
      <thead>
        <tr>
          <th>登记编号</th>
          <th>作品名称</th>
          <th>拟署名</th>
          <th>状态</th>
          <th>认领人</th>
          <th>签名时间</th>
          <th>回执号</th>
          <th>证书号</th>
          <th>争议</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in batch.items" :key="item.登记编号" :data-testid="`item-${item.登记编号}`" :data-status="item.状态">
          <td>{{ item.登记编号 }}</td>
          <td>{{ item.作品名称 }}</td>
          <td>{{ item.拟署名 }}</td>
          <td>{{ item.状态 }}</td>
          <td>{{ item.认领人 || '—' }}</td>
          <td>{{ item.签名时间 || '—' }}</td>
          <td>{{ item.回执号 || '—' }}</td>
          <td>{{ item.证书号 || '—' }}</td>
          <td>{{ item.争议 ? item.争议.状态 : '—' }}</td>
          <td class="row-actions">
            <template v-if="item.状态 === '待认领'">
              <button class="link" type="button" :data-testid="`accept-${item.登记编号}`" @click="doRespond(item, '接受')">接受</button>
              <button class="link" type="button" :data-testid="`return-${item.登记编号}`" @click="doRespond(item, '退回')">退回</button>
            </template>
            <button
              v-if="item.状态 === '待认领' || item.状态 === '已认领'"
              class="link"
              type="button"
              :data-testid="`claim-${item.登记编号}`"
              @click="openClaim(item)"
            >认领异议</button>
            <button
              v-if="item.状态 === '争议中'"
              class="link"
              type="button"
              :data-testid="`resolve-${item.登记编号}`"
              @click="openResolve(item)"
            >裁定争议</button>
            <button
              class="link"
              type="button"
              :data-testid="`cert-${item.登记编号}`"
              @click="doSingleCertificate(item)"
            >单件证明</button>
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="report" class="reconcile-box" data-testid="reconcile-report">
      <h4>逐件对账（{{ report.批次号 }}，第 {{ report.发送次数 }} 次送达）</h4>
      <p class="flow-message">{{ report.对账结果 }}</p>
      <table class="data-table">
        <thead>
          <tr>
            <th>登记编号</th><th>作品名称</th><th>拟署名</th><th>认领人</th><th>状态</th>
            <th>签名时间</th><th>回执号</th><th>证书号</th><th>争议</th><th>署名变更</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="line in report.明细" :key="line.登记编号">
            <td>{{ line.登记编号 }}</td>
            <td>{{ line.作品名称 }}</td>
            <td>{{ line.拟署名 }}</td>
            <td>{{ line.认领人 }}</td>
            <td>{{ line.状态 }}</td>
            <td>{{ line.签名时间 }}</td>
            <td>{{ line.回执号 }}</td>
            <td>{{ line.证书号 }}</td>
            <td>{{ line.争议 }}</td>
            <td>{{ line.署名变更 }}</td>
          </tr>
        </tbody>
      </table>
      <p class="cert-line">
        成组证明：{{ report.汇总.成组证明.join('、') || '—' }}；
        单件证明：{{ report.汇总.单件证明.join('、') || '—' }}
      </p>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="batch-create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>创建认领批次</h3>
        <label class="create-field">
          <span>批次号（留空自动生成）</span>
          <input v-model="createForm.批次号" data-testid="create-批次号" />
        </label>
        <label class="create-field">
          <span>交接工作室</span>
          <input v-model="createForm.交接工作室" data-testid="create-交接工作室" required />
        </label>
        <label class="create-field">
          <span>负责人</span>
          <input v-model="createForm.负责人" data-testid="create-负责人" />
        </label>
        <label class="create-field">
          <span>拟署名作品清单（每行：登记编号,拟署名；重名作品必须按登记编号分行填写）</span>
          <textarea
            v-model="createForm.itemsText"
            rows="5"
            data-testid="create-items"
            placeholder="扇-01,甲&#10;扇-02,甲&#10;扇-03,甲"
            required
          ></textarea>
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-batch" type="submit">确认创建</button>
        </div>
      </form>
    </div>

    <div v-if="dialog.show" class="modal-backdrop" data-testid="artisan-dialog">
      <form class="modal" @submit.prevent="submitDialog">
        <h3>{{ dialog.title }}</h3>
        <p class="page-desc">作品 {{ dialog.regNo }}（按登记编号办理，不受重名影响）</p>
        <label class="create-field">
          <span>传承人</span>
          <select v-model="dialog.artisan" data-testid="dialog-artisan" required>
            <option value="" disabled>选择传承人</option>
            <option v-for="name in artisanNames" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>说明</span>
          <input v-model="dialog.remark" data-testid="dialog-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog.show = false">取消</button>
          <button class="btn primary" data-testid="dialog-submit" type="submit">确认</button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import { attributionApi, listEntries } from '@/api/backend-service'

const emit = defineEmits<{ (e: 'changed'): void }>()

const batches = ref<any[]>([])
const selectedNo = ref('')
const batch = ref<any | null>(null)
const report = ref<any | null>(null)
const message = ref('')
const showCreate = ref(false)
const artisanNames = ref<string[]>([])

const createForm = reactive({ 批次号: '', 交接工作室: '', 负责人: '', itemsText: '' })
const dialog = reactive({ show: false, title: '', kind: '', regNo: '', artisan: '', remark: '' })

async function loadBatches(keepSelection = true) {
  const result = await attributionApi.listBatches()
  batches.value = (result.items as any[]) || []
  if (!keepSelection && batches.value.length) {
    selectedNo.value = batches.value[batches.value.length - 1].批次号
  }
  if (selectedNo.value) await loadBatch()
}

async function loadBatch() {
  report.value = null
  if (!selectedNo.value) {
    batch.value = null
    return
  }
  const result = await attributionApi.getBatch(selectedNo.value)
  batch.value = result.ok ? result.entry : null
  if (!result.ok) message.value = result.message
}

async function run(action: () => Promise<any>) {
  message.value = ''
  try {
    const result = await action()
    message.value = result.message
    await loadBatches()
    emit('changed')
  } catch (error) {
    message.value = error instanceof Error ? error.message : '操作失败'
  }
}

function parseItems(text: string): Record<string, string>[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [regNo, artisan] = line.split(/[,，]/).map((part) => part.trim())
      return { 登记编号: regNo || '', 拟署名: artisan || '' }
    })
}

async function submitCreate() {
  showCreate.value = false
  await run(async () => {
    const result = await attributionApi.createBatch(
      { 批次号: createForm.批次号, 交接工作室: createForm.交接工作室, 负责人: createForm.负责人 },
      parseItems(createForm.itemsText),
    )
    if (result.ok && result.entry) selectedNo.value = result.entry.批次号
    return result
  })
}

async function doConfirm() {
  await run(() => attributionApi.confirmBatch(selectedNo.value))
}

async function doResend() {
  await run(() => attributionApi.resendBatch(selectedNo.value))
}

async function doGroupCertificate() {
  await run(() => attributionApi.groupCertificate(selectedNo.value))
}

async function doReconcile() {
  message.value = ''
  const result = await attributionApi.reconcile(selectedNo.value)
  if (result.ok) {
    report.value = result
  } else {
    message.value = result.message
  }
}

async function doRespond(item: any, action: string) {
  await run(() => attributionApi.respond(selectedNo.value, item.登记编号, item.拟署名, action))
}

function openClaim(item: any) {
  Object.assign(dialog, { show: true, title: '认领异议登记', kind: 'claim', regNo: item.登记编号, artisan: '', remark: '' })
}

function openResolve(item: any) {
  Object.assign(dialog, { show: true, title: '争议裁定', kind: 'resolve', regNo: item.登记编号, artisan: '', remark: '' })
}

async function submitDialog() {
  const { kind, regNo, artisan, remark } = dialog
  dialog.show = false
  await run(() =>
    kind === 'claim'
      ? attributionApi.claim(selectedNo.value, regNo, artisan, remark)
      : attributionApi.resolve(selectedNo.value, regNo, artisan, remark),
  )
}

async function doSingleCertificate(item: any) {
  await run(() => attributionApi.singleCertificate(selectedNo.value, item.登记编号))
}

onMounted(async () => {
  try {
    const artisans = await listEntries('artisan')
    artisanNames.value = artisans.items.map((row) => String(row.姓名))
  } catch {
    artisanNames.value = []
  }
  await loadBatches(false)
})
</script>
