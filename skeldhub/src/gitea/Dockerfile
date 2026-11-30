# Gitea + SkeldHub theme baked in (custom dir outside the data volume, so theme
# updates ship with the image instead of being stuck in an old volume).
FROM gitea/gitea:28.3.0-rootless
ENV GITEA_CUSTOM=/opt/skeldhub/custom
COPY --chown=1000:1000 --chmod=u+rwX,go+rX custom /opt/skeldhub/custom
