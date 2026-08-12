import fs from 'node:fs/promises';
import path from 'node:path';
import { SpreadsheetFile, Workbook } from '@oai/artifact-tool';

const root = '/Users/xiaoyu/Documents/ale/repairs/build/2405-current-agent';
const task = path.join(root, 'task');
const renders = path.join(root, 'workbook-renders');
await fs.mkdir(renders, { recursive: true });
const head = { fill: '#315D72', font: { bold: true, color: '#FFFFFF' }, wrapText: true };
const body = { wrapText: true, verticalAlignment: 'top', borders: { bottom: { style: 'thin', color: '#D4E0E5' } } };
function addSheet(book, name, rows, widths) {
  const sheet = book.worksheets.add(name);
  const range = sheet.getRangeByIndexes(0, 0, rows.length, widths.length);
  range.values = rows;
  range.format = body;
  sheet.getRangeByIndexes(0, 0, 1, widths.length).format = head;
  widths.forEach((width, index) => { sheet.getRangeByIndexes(0, index, rows.length, 1).format.columnWidth = width; });
  range.format.autofitRows();
  sheet.freezePanes.freezeRows(1);
  sheet.showGridLines = false;
}
async function finish(book, label, output) {
  for (const sheet of book.worksheets.items) {
    const preview = await book.render({ sheetName: sheet.name, autoCrop: 'all', scale: 1.25, format: 'png' });
    await fs.writeFile(path.join(renders, `${label}-${sheet.name}.png`), new Uint8Array(await preview.arrayBuffer()));
  }
  const errors = await book.inspect({ kind: 'match', searchTerm: '#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A', options: { useRegex: true, maxResults: 100 }, maxChars: 5000 });
  await fs.writeFile(path.join(renders, `${label}.errors.ndjson`), errors.ndjson, 'utf8');
  const structure = await book.inspect({ kind: 'sheet,table', include: 'id,name,values', tableMaxRows: 100, tableMaxCols: 8, maxChars: 45000 });
  await fs.writeFile(path.join(task, `${output}.inspect.ndjson`), structure.ndjson, 'utf8');
  const file = await SpreadsheetFile.exportXlsx(book);
  await file.save(path.join(task, output));
}

const answer = Workbook.create();
addSheet(answer, '交付物答案清单', [
  ['交付物名称', '固定路径或命名规则', '用途', '判定方式'],
  ['供应商Chart', 'output/chart/vendor-relay', '保留供应商基线并供Helm渲染', '运行Helm lint并核对Chart内容'],
  ['PostRenderer入口', 'output/post-renderer/policy-injector.cmd', '供Windows版Helm调用策略程序', '由helm template通过post-renderer实际调用'],
  ['策略程序', 'output/post-renderer/policy_injector.py', '从标准输入处理Helm多文档YAML', '回放两个环境与冲突环境'],
  ['staging候选清单', 'output/renders/staging.yaml', '交给staging发布审批', '结构化解析对象与策略字段'],
  ['production候选清单', 'output/renders/production.yaml', '交给production发布审批', '结构化解析对象与策略字段'],
  ['策略变化记录', 'output/results/policy_changes.csv', '连接环境、Deployment与受管字段', '按environment和deployment核对'],
  ['受保护字段记录', 'output/results/protected_fields.csv', '说明供应商关键字段保持情况', '按environment和deployment核对'],
  ['环境摘要', 'output/results/environment_summary.csv', '供版本负责人定位环境策略', '按environment核对'],
  ['冲突记录', 'output/results/conflict_result.json', '记录异值变更单的阻塞结果', '结合真实进程结果核对'],
  ['发布说明', 'output/README.txt', '说明各目录用途与发布人接手方式', '读取正文并与产物互证'],
], [32, 76, 64, 58]);
addSheet(answer, '固定字段答案', [
  ['交付物或对象', '字段路径', '正确值', '来源与验证'],
  ['全部Deployment', 'metadata.annotations.platform.example/policy-revision', 'policy-v4', 'policy_contract.json的revision'],
  ['全部Pod模板', 'metadata.annotations.platform.example/policy-revision', 'policy-v4', 'policy_contract.json的revision'],
  ['staging对象', 'change ticket', 'CHG-823', 'staging策略合同'],
  ['production对象', 'change ticket', 'CHG-829', 'production策略合同'],
  ['staging Pod模板', 'platform.example/service-tier', 'general', 'staging策略合同'],
  ['production Pod模板', 'platform.example/service-tier', 'critical', 'production策略合同'],
  ['全部Pod', 'securityContext.seccompProfile.type', 'RuntimeDefault', '策略合同'],
  ['全部容器', 'securityContext.readOnlyRootFilesystem', 'true', '策略合同'],
  ['全部容器', 'securityContext.allowPrivilegeEscalation', 'false', '策略合同'],
  ['全部容器', 'securityContext.capabilities.drop', 'ALL', '策略合同'],
  ['冲突运行', 'managed field', 'platform.example/change-ticket', 'production-conflict.yaml与冲突记录'],
  ['冲突运行', 'reason', 'managed_field_collision', 'conflict_result.json'],
  ['两个正常环境', 'status', 'READY', 'environment_summary.csv'],
], [40, 68, 50, 68]);
addSheet(answer, '固定集合答案', [
  ['交付物或对象', '字段或集合', '正确集合', '判定方式'],
  ['环境候选清单', 'environment', 'staging、production', '集合精确匹配'],
  ['目标工作负载', 'Deployment名称', 'vendor-relay-api、vendor-relay-worker', '按对象主键核对'],
  ['受保护对象', 'kind', 'Service、ConfigMap', '处理前后对象精确匹配'],
  ['容器保护字段', '字段名', 'name、image、args、env、ports', '按容器name联结后比较'],
  ['容器移除能力', 'capabilities.drop', 'ALL', '集合精确匹配'],
  ['staging拓扑结果', 'whenUnsatisfiable', 'ScheduleAnyway', '精确匹配合同'],
  ['production拓扑结果', 'whenUnsatisfiable', 'DoNotSchedule', '精确匹配合同'],
], [38, 46, 92, 60]);
addSheet(answer, '固定数值答案', [
  ['交付物或对象', '字段或位置', '正确值', '容差', '来源与验证'],
  ['staging Deployment', 'topologySpreadConstraints.maxSkew', 2, 0, 'policy_contract.json的staging配置'],
  ['production Deployment', 'topologySpreadConstraints.maxSkew', 1, 0, 'policy_contract.json的production配置'],
  ['relay容器', 'containerPort', 8080, 0, '供应商Chart'],
  ['Service', 'port', 80, 0, '供应商Chart'],
], [38, 60, 24, 22, 72]);
addSheet(answer, '允许变体答案', [
  ['对象', '允许变化', '不可变化', '判定方式'],
  ['PostRenderer实现', '程序内部结构、函数拆分和日志写法可以变化', '必须由Helm调用，成功YAML写stdout，冲突时无部分输出', '实际回放正常与冲突输入'],
  ['YAML清单', '文档顺序、键序、缩进和空行可以变化', '对象身份、合同值、Service关系和受保护字段不能变化', '结构化解析后比较'],
  ['Chart目录', '辅助模板和注释可以变化', '供应商对象语义与values入口不能变化', 'Helm lint与template后比较'],
  ['CSV记录', '行序可以变化', '表头、业务主键和字段值不能变化', '按业务主键排序比较'],
  ['发布说明', '措辞和段落组织可以变化', '环境用途、冲突状态和目录职责不能写错', '与实际产物交叉核对'],
], [34, 78, 90, 64]);
await finish(answer, '关键标准答案', '关键标准答案.xlsx');

const spec = Workbook.create();
addSheet(spec, '任务规格', [
  ['模块', '规格内容'],
  ['任务ID', 'vendor_chart_policy_overlay'],
  ['主软件', 'Helm'],
  ['辅助工具', 'PowerShell7、Python3.12、PyYAML6.0.2和UTF-8文本编辑器'],
  ['输入来源', '内容转发服务版本组提供的供应商Chart、环境values与平台策略合同'],
  ['输入获取方式', '从交接压缩包解压到Windows11本地目录'],
  ['原始输入文件', 'vendor-chart目录、environment_values目录、policy_contract.json和README.txt'],
  ['目标输出文件', 'output/chart、output/post-renderer、output/renders、output/results和output/README.txt'],
  ['核心操作链', '阅读合同与Chart→检查供应商基线→编写PostRenderer→渲染环境候选→比较受保护字段→处理冲突→整理发布材料'],
  ['PostRenderer入口', 'Helm通过post-renderer执行Windows批处理入口，程序从stdin读取完整YAML流并把成功结果写入stdout'],
  ['策略选择', 'staging与production从policy_contract.json选择各自change ticket、service tier、maxSkew和whenUnsatisfiable'],
  ['受管字段', 'revision、change ticket、service tier、topologySpreadConstraints、Pod seccomp与全部容器securityContext'],
  ['受保护字段', '对象复合身份、Service、ConfigMap、Deployment selector以及容器name、image、args、env和ports'],
  ['关联闭合', 'Service selector等于同名Deployment selector.matchLabels，并匹配Pod模板标签'],
  ['碰撞处理', '受管字段已有不同值时本次渲染失败，stdout为空，错误信息定位冲突字段'],
  ['环境产物', '两个正常环境分别形成候选清单，环境摘要和策略变化表能回查对应合同值'],
  ['完成条件', 'Chart可通过Helm检查，两份候选清单符合合同，受保护字段保持，冲突输入没有形成部分YAML'],
  ['可验证点', 'Helm退出码、对象主键、合同字段、容器name联结、Service选择器、stdout与冲突记录'],
  ['不适合作为评分点的内容', '编辑器、脚本内部函数拆分、YAML键序、文档顺序、CSV行序、临时目录和文字排版'],
], [34, 142]);
await finish(spec, '任务规格转化', '任务规格转化.xlsx');
