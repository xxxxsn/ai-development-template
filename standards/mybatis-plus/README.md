# MyBatis-Plus 数据访问实践

针对使用 MyBatis-Plus 的项目。接口与数据库规则分别见[后端约定](../../rules/BACKEND.md)、[数据库约定](../../rules/DATABASE.md)。

## 模型与查询

- 持久化实体仅映射数据库列。请求对象、返回对象与实体按用途分开，用户提交内容不能覆盖组织、所有者、审批状态和版本等受控字段。
- 新增字段时同步检查表定义、列映射、空值策略、自动填充、逻辑删除、查询投影和迁移。区分“未提交该字段”和“明确清空”。
- 固定筛选优先使用类型明确的列引用。动态排序把公开排序名映射为已批准的列。复杂关联或统计适合独立映射语句，参数绑定使用占位参数。
- 插件和拦截器的实际行为取决于项目配置。对自定义映射、批量任务和管理入口分别验证权限与逻辑删除条件是否生效。

## 示例：按组织和版本取消预约

下面是服务方法中的示意片段。假设使用手工版本更新，未对同一语句重复启用自动版本修改。版本号先完成有效范围检查。

```java
LambdaUpdateWrapper<BookingEntity> update = Wrappers.lambdaUpdate();
update.eq(BookingEntity::getOrganizationId, actor.organizationId())
      .eq(BookingEntity::getId, bookingId)
      .eq(BookingEntity::getVersion, expectedVersion)
      .eq(BookingEntity::getStatus, "CONFIRMED")
      .set(BookingEntity::getStatus, "CANCELLED")
      .set(BookingEntity::getVersion, Math.addExact(expectedVersion, 1L));

int affected = bookingMapper.update(null, update);
if (affected != 1) {
    throw new BookingConflictException("记录不可用或已发生变化");
}
```

**正例**：结合资源权限检查和组织过滤，更新时同时限制主键、版本和旧状态。影响行数与预期不符时回滚，必要时在授权范围内重读。

**反例**：只按客户端传入的主键更新整个实体。它可能覆盖本次无权修改的字段，或把并发更新悄悄冲掉。

## 批量与性能

1. 分页始终有稳定排序和唯一键兜底。检查分页拦截器及总数统计逻辑，关联查询避免一条主记录重复计数。
2. 用查询记录确认没有循环逐行访问数据库。批量作业限制单批条数，保留重试游标并定义部分失败语义。
3. 不允许由客户端直接控制 SQL 片段、裸列名和任意表名。空筛选、空集合、空更新分别有明确分支，不能让缺少条件扩大更新范围。
4. 核对生成 SQL、索引和返回字段。测试日志脱敏，生产不打印包含个人数据的参数。

## 完成检查

- [ ] 跨组织、旧版本、重复取消、空参数分别覆盖。
- [ ] 新字段有中文数据库注释及实体含义说明。
- [ ] 逻辑删除后查询、恢复和唯一键行为可预测。
- [ ] 分页总数、排序、关联行与实际 SQL 一致。
