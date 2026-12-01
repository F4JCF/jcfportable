# Consignes pour les évolutions de JCF Portable

À chaque modification livrée à l'utilisateur :

1. Augmenter `VERSION` dans `jcfportable/__init__.py` (0.2.0 → 0.2.1 pour une correction, 0.3.0 pour une nouveauté).
   C'est le changement de numéro qui déclenche la publication d'une *Release* vX.Y.Z par GitHub Actions,
   et donc la fenêtre « Mise à jour disponible » chez les utilisateurs.
2. Réécrire `NOTES.md` : nouveautés de la version, en français simple (affichées dans la fenêtre de mise à jour
   et sur la page GitHub).
3. Mettre à jour le mode d'emploi `jcfportable/assets/manuel/manuel.html` (exporté en PDF par Aide → « Mode
   d'emploi (PDF) » et publié avec chaque version) : décrire la nouvelle fonction dans le bon chapitre, corriger
   ce qui a changé. Le mode d'emploi décrit l'état actuel du logiciel ; l'historique reste dans les notes de version.
4. Garder les noms de fichiers publiés sans numéro de version (`JCFPortable.exe`, `JCFPortable-Setup.exe`,
   `JCFPortable-x86_64.AppImage`, `jcfportable_amd64.deb`, `JCFPortable.apk`) : le module `updater.py` les cherche par leur nom.

L'utilisateur ne peut pas lancer Python : toujours livrer par GitHub Actions (exécutables Windows et Linux, APK Android).

Android : l'interface est `android/main.py` (Kivy) ; elle réutilise les modules sans Qt du paquet
`jcfportable` (copiés dans `android/` par le job « android » du workflow). Tout module utilisé par Android
ne doit pas importer PySide6. L'APK est signé avec la clé des secrets GitHub `ANDROID_KEYSTORE` (keystore en base64, alias
`jcfportable`) et `ANDROID_KEYSTORE_PASSWORD` : ne jamais la changer, sinon les téléphones refusent la mise à
jour. La clé n'est jamais versionnée dans le dépôt.
