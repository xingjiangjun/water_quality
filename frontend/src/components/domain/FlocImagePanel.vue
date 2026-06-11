<script setup lang="ts">
/** 矾花图像数据处理（预留）：流程框架已定，等图像数据落地后接入后端实现。 */
const stages = [
  { title: '图像包上传', desc: '按日期/相机批量上传矾花图像（zip 或目录）', icon: '📦' },
  { title: '质量筛查', desc: '模糊、过曝、补光异常自动检测，剔除不可用图像', icon: '🔍' },
  { title: '特征提取', desc: '矾花数量、面积分布、纹理、深度模型 embedding', icon: '🧮' },
  { title: '滞后对齐', desc: '图像时刻 τ 对齐 τ + 24 min 出水浊度标签', icon: '⏱' },
  { title: '输出训练表', desc: '生成 train_image_forward 图像训练集', icon: '📤' }
]
</script>

<template>
  <div>
    <el-alert
      type="info"
      :closable="false"
      show-icon
      title="矾花图像处理流水线尚未启用：相机自 2025-09 已安装，等历史图像数据确认可用后，此模块将按以下流程实现。"
      class="reserve-alert"
    />

    <div class="stage-grid">
      <div v-for="(stage, index) in stages" :key="stage.title" class="glass-card stage-card">
        <div class="stage-index">{{ index + 1 }}</div>
        <div class="stage-icon">{{ stage.icon }}</div>
        <div class="stage-title">{{ stage.title }}</div>
        <div class="stage-desc">{{ stage.desc }}</div>
      </div>
    </div>

    <div class="glass-card is-static upload-placeholder">
      <el-upload drag disabled action="#" class="disabled-upload">
        <div class="placeholder-text">
          <div class="placeholder-title">图像批量上传（待启用）</div>
          <div class="placeholder-sub">
            后端接口已预留：POST /api/v1/pipeline/floc-images
          </div>
        </div>
      </el-upload>
    </div>
  </div>
</template>

<style scoped>
.reserve-alert {
  margin-bottom: 18px;
}

.stage-grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  margin-bottom: 18px;
}

.stage-card {
  position: relative;
  padding: 18px 16px;
  text-align: center;
  opacity: 0.85;
}

.stage-index {
  position: absolute;
  top: 10px;
  left: 12px;
  font-size: 12px;
  color: var(--wq-text-secondary);
}

.stage-icon {
  font-size: 26px;
}

.stage-title {
  margin-top: 8px;
  font-size: 14px;
  font-weight: 600;
}

.stage-desc {
  margin-top: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
  line-height: 1.6;
}

.upload-placeholder {
  padding: 18px 20px;
}

.placeholder-title {
  font-size: 14px;
  color: var(--wq-text-secondary);
}

.placeholder-sub {
  margin-top: 6px;
  font-size: 11px;
  color: var(--wq-text-secondary);
  font-family: monospace;
}

@media (max-width: 1100px) {
  .stage-grid {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
