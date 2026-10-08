# ES 7.13.4 + IK 中文分词插件（版本必须严格 = 7.13.4，与本地一致）
# 构建时联网下载插件：https://release.infinilabs.com 国内可达
FROM elasticsearch:7.13.4
RUN bin/elasticsearch-plugin install --batch \
  https://release.infinilabs.com/analysis-ik/stable/elasticsearch-analysis-ik-7.13.4.zip
