import logging
import os
from digitalio import DigitalInOut
import busio

########################################################################
#
#   Options générales

### Journalisation (Logging)
log_level = logging.INFO
log_format = '%(asctime)s %(levelname)s %(name)s: %(message)s'

### Serveur
listening_port = 80

########################################################################
# Informations de coût
#
# Utilisées pour calculer une estimation du coût avant une cuisson, ainsi
# que le coût réel pendant la cuisson. Mon four possède trois résistances
# qui, lorsque les interrupteurs sont sur « high », consomment 9460 watts.
kwh_rate        = 0.2132  # coût par kilowattheure selon currency_type pour calculer le coût de la cuisson
kw_elements     = 9.460 # puissance des résistances du four en kilowatts lorsqu'elles sont actives
currency_type   = "€"   # Symbole monétaire affiché lors du calcul du coût de la cuisson

########################################################################
#
# Configuration matérielle (numérotation des broches en mode BCM)
#
# kiln-controller.py utilise l'interface SPI de la bibliothèque blinka pour lire
# les données de température depuis l'adafruit-31855 ou l'adafruit-31856.
# Blinka prend en charge de nombreuses cartes. Seul le Raspberry Pi a été testé.
#
# Vous devez d'abord choisir entre le SPI matériel (hardware) ou logiciel (software).
# 
# SPI matériel (Hardware SPI)
#
# - plus rapide
# - nécessite 3 broches GPIO précises sur Raspberry Pi
# - aucune broche n'est listée dans ce fichier de configuration
# 
# SPI logiciel (Software SPI)
#
# - plus lent (sans impact pour la lecture d'un thermocouple)
# - peut utiliser n'importe quelles broches GPIO
# - les broches doivent être spécifiées dans ce fichier de configuration

#######################################
# Broches SPI si vous choisissez le SPI matériel #
#######################################
# Sur Raspberry Pi, vous DEVEZ utiliser des broches
# prédéfinies pour le SPI matériel. Pour l'adafruit-31855, seules 3 broches sont utilisées :
#
#    SPI0_SCLK = broche BCM 11 = CLK sur l'adafruit-31855
#    SPI0_MOSI = broche BCM 10 = non connecté
#    SPI0_MISO = broche BCM 9  = D0 sur l'adafruit-31855
#   
# plus une sortie GPIO reliée à CS. Vous pouvez utiliser la broche GPIO de votre choix.
# J'ai choisi la broche GPIO 5 :
#
#    GPIO5    = broche BCM 5   = CS sur l'adafruit-31855
#
# Remarque : AUCUNE broche n'est configurée dans ce fichier pour le SPI matériel.

#######################################
# Broches SPI si vous choisissez le SPI logiciel #
#######################################
# Pour le SPI logiciel, vous pouvez choisir les broches GPIO de votre choix.
# Vous devez relier clock, mosi, miso et cs chacune à une broche GPIO
# et les configurer ci-dessous selon vos branchements.

#######################################
# Le SPI est autoconfiguré !!!
#######################################
# Que vous choisissiez le SPI matériel ou logiciel, il est détecté automatiquement.
# Si vous renseignez les broches ci-dessous, le SPI logiciel est supposé.

#######################################
# Sortie de commande du relais
#######################################
# Une seule broche GPIO commande le relais qui pilote le four.
# J'utilise la broche GPIO 23.

try:
    import board
    spi_sclk  = board.D10      #board.D17    #horloge SPI
    spi_miso  = board.D17     #board.D27    #SPI Microcomputer In Serial Out
    spi_cs    = board.D27      #board.D22    #SPI Chip Select
    spi_mosi  = board.D22      #board.D10    #SPI Microcomputer Out Serial In (non connecté)
    gpio_heat = board.D26      #board.D26    #sortie qui commande le relais
    gpio_heat_invert = False #inverse l'état de sortie
except (NotImplementedError,AttributeError):
    print("not running on blinka recognized board, probably a simulation")

#######################################
### Cartes d'interface pour thermocouple
#######################################
# Seules deux cartes d'interface sont prises en charge.
#   max31855 - prend uniquement en charge les thermocouples de type K
#   max31856 - prend en charge de nombreux thermocouples
max31855 = 0
max31856 = 1
# décommentez ces deux lignes si vous utilisez un MAX-31856
import adafruit_max31856
thermocouple_type = adafruit_max31856.ThermocoupleType.K

# voici les types de thermocouples possibles pour le MAX-31856
#   ThermocoupleType.B
#   ThermocoupleType.E
#   ThermocoupleType.J
#   ThermocoupleType.K
#   ThermocoupleType.N
#   ThermocoupleType.R
#   ThermocoupleType.S
#   ThermocoupleType.T

########################################################################
#
# Si la température de votre four est supérieure à la température de départ
# du programme lorsque vous cliquez sur Démarrer, passe directement au premier
# point du programme correspondant à la température actuelle du four.
seek_start = True

########################################################################
#
# cycle de service (duty cycle) global du système, en secondes
# 
# Toutes les N secondes, une décision est prise pour activer/désactiver le(s)
# relais et pendant quelle durée. Le thermocouple est lu
# temperature_average_samples fois durant cet intervalle et la valeur moyenne est utilisée.
sensor_time_wait = 2


########################################################################
#
#   Paramètres PID
#
# Ces paramètres contrôlent l'évolution de la température du four. Ces réglages
# fonctionnent bien avec le four simulé. Vous devez les ajuster pour votre propre
# four. Notez que le paramètre intégral pid_ki est inversé : plus la valeur est
# petite, plus l'action intégrale est forte.
pid_kp = 4.108648522626079     #pid_kp = 10   # Proportionnel 25,200,200
pid_ki = 43.445871531786956    #pid_ki = 80   # Intégral
pid_kd = 183.35235985298786    #pid_kd = 220.83497910261562 # Dérivé


########################################################################
#
# Chauffage initial et saturation de l'intégrale (Integral Windup)
#
# ce paramètre est obsolète et n'est plus utilisé. Ce comportement est
# désormais actif par défaut et correspond au fonctionnement attendu.
stop_integral_windup = True

########################################################################
#
#   Paramètres de simulation
simulate = False
sim_t_env      = 65   # deg
sim_c_heat     = 500.0  # J/K  capacité thermique de l'élément chauffant
sim_c_oven     = 5000.0 # J/K  capacité thermique du four
sim_p_heat     = 5450.0 # W    puissance de chauffe du four
sim_R_o_nocool = 0.5   # K/W  résistance thermique four -> environnement
sim_R_o_cool   = 0.05   # K/W  idem avec refroidissement
sim_R_ho_noair = 0.1    # K/W  résistance thermique élément chauffant -> four
sim_R_ho_air   = 0.05   # K/W  idem avec circulation d'air interne

# si vous souhaitez que les simulations s'exécutent plus vite que le temps réel,
# vous pouvez monter jusqu'à 1000 pour accélérer la simulation d'un facteur 1000.
sim_speedup_factor = 1


########################################################################
#
#   Paramètres de temps et de température
#
# Si vous modifiez temp_scale, tous les réglages de ce fichier sont censés
# être exprimés dans cette unité.
temp_scale          = "c" # c = Celsius | f = Fahrenheit - Unité d'affichage
time_scale_slope    = "h" # s = Secondes | m = Minutes | h = Heures - Pente affichée en temp_scale par time_scale_slope
time_scale_profile  = "m" # s = Secondes | m = Minutes | h = Heures - Saisie et affichage du temps cible selon time_scale_profile

# coupure d'urgence du programme si cette température est atteinte ou dépassée.
# Cela coupe uniquement le programme. Si votre relais statique (SSR) fonctionne,
# le four refroidira naturellement. S'il est défaillant / en court-circuit / fermé,
# le four recevra la pleine puissance jusqu'à provoquer un incendie.
# Cela ne remplace ni la surveillance du four ni l'utilisation d'un coupe-circuit (kiln-sitter).
emergency_shutoff_temp = 2264 # cône 7

# Si la température actuelle est hors de la fenêtre de contrôle PID,
# retarde le programme jusqu'à ce qu'elle y revienne. Cela permet de chauffer
# et refroidir aussi vite que possible sans reprendre avant d'avoir atteint la température.
kiln_must_catch_up = True

# Ce paramètre est requis.
# Il définit la fenêtre dans laquelle s'applique le contrôle PID.
# En dehors de cette fenêtre (N degrés sous ou au-dessus de la consigne actuelle),
# les résistances sont soit à 100 % (four trop froid), soit à 0 % (four trop chaud).
# Aucune composante intégrale ne s'accumule hors de la fenêtre. Plus la fenêtre est
# grande, plus l'intégrale accumulée sera importante. Doit être un entier positif.
                                                                  
pid_control_window = 5 # degrés

# Décalage (offset) du thermocouple
# Si vous placez votre thermocouple dans de l'eau glacée et qu'il indique 36 °F, vous pouvez
# régler ce décalage sur -4 pour compenser. Cela signifie probablement que vous utilisez un
# thermocouple de piètre qualité. Investissez dans un meilleur thermocouple.
thermocouple_offset=-13

# Nombre d'échantillons de température à prélever au cours de chaque cycle de fonctionnement.
# Plus ce nombre est élevé, plus la charge sur la carte est importante. Les thermocouples
# de type K ont une précision d'environ 1/2 °C.
# La médiane de ces échantillons est utilisée pour déterminer la température.
temperature_average_samples = 10

# Filtrage de la fréquence secteur (AC) du thermocouple - mettre à True en zone 50 Hz, sinon False pour 60 Hz
ac_freq_50hz = True

########################################################################
# Urgences - ou peut-être pas
########################################################################
# Diverses situations d'urgence peuvent survenir, notamment :
# - température trop élevée (emergency_shutoff_temp dépassée)
# - perte de connexion avec le thermocouple
# - erreur inconnue du thermocouple
# - trop d'erreurs du thermocouple en peu de temps
# Dans certains cas, vous pouvez vouloir ignorer une erreur précise, la journaliser
# et poursuivre le programme au lieu d'arrêter le processus.
#
# Ne passez ces options à True que si vous rencontrez un problème et
# SOUHAITEZ l'ignorer pour terminer une cuisson.
ignore_temp_too_high = False
ignore_tc_lost_connection = False
ignore_tc_cold_junction_range_error = False
ignore_tc_range_error = False
ignore_tc_cold_junction_temp_high = False
ignore_tc_cold_junction_temp_low = False
ignore_tc_temp_high = False
ignore_tc_temp_low = False
ignore_tc_voltage_error = False
ignore_tc_short_errors = False
ignore_tc_unknown_error = False

# Court-circuite toutes les erreurs possibles de thermocouple et empêche
# l'arrêt du processus.
ignore_tc_too_many_errors = False

########################################################################
# redémarrages automatiques - en cas de baisse de tension entraînant le
# redémarrage du Raspberry Pi, le four reprend là où il s'était arrêté dans
# le programme de cuisson. Cela ne se produit que si le courant revient avant
# l'expiration de automatic_restart_window (en minutes). Le processus
# kiln-controller.py doit démarrer automatiquement au boot pour que cela fonctionne.
                                            
# NE placez PAS automatic_restart_state_file dans /tmp : l'OS pourrait le
# supprimer au démarrage.
# Le fichier d'état est écrit sur disque toutes les sensor_time_wait secondes
# (2 s par défaut), dans le même dossier que config.py.
automatic_restarts = True
automatic_restart_window = 15 # durée maximale en minutes depuis la coupure
automatic_restart_state_file = os.path.abspath(os.path.join(os.path.dirname( __file__ ),'state.json'))

########################################################################
# chargement des programmes de cuisson depuis ce répertoire
# Dépôt créé pour que chacun puisse partager des programmes ; l'objectif est
# de charger les programmes depuis ce dépôt par défaut.
# Voir https://github.com/jbruce12000/kiln-profiles
kiln_profiles_directory = os.path.abspath(os.path.join(os.path.dirname( __file__ ),"storage", "profiles"))
#kiln_profiles_directory = os.path.abspath(os.path.join(os.path.dirname( __file__ ),'..','kiln-profiles','pottery'))


########################################################################
# limitation de puissance à basse température (throttling)
# Les résistances ont beaucoup de puissance et ont tendance à dépasser
# fortement la consigne à basse température. Sous la consigne, hors de la
# fenêtre PID et sous throttle_below_temp, seules throttle_percent % des
# résistances sont utilisées au maximum.
# Pour désactiver cette limitation, réglez throttle_percent sur 100.
throttle_below_temp = 300
throttle_percent = 20
